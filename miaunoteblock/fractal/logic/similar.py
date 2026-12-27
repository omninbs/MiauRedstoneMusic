"""重复 / 相似片段检测：给「复用」提供候选段和量化收益。

复用（一个音符盒播多个音、Loop 播重复段）第一步不是搭红石，而是先把歌里
**哪两段其实是同一段**找出来。本模块只做分析，不碰几何：

* **精确重复**：两段逐 tick 的音符集合完全相同 —— 可以直接用一条链 + 抽头
  复用，或 Loop 压缩；
* **相似重复**：允许少量 tick 不同（和声/加花），用带容差的滑动窗口找最长
  相似段 —— 对应「共享链 + 分支」；
* **覆盖统计**：贪心挑互不重叠的段，给出「有多少 tick / 音符可以复用」的
  上限，用来判断这首值不值得上复用结构。

算法：把整首按 tick 切成列（每列是该 tick 的音符集合排序元组），用
**对角线扫描**找 ``cols[i] == cols[j]`` 的连续段：固定距离 ``d = j - i``，
沿对角线走一遍就是 O(1) 内存的 O(n²) 检测，708 tick 约 50 万次比较。
重叠段（``d < length``，例如每 2 tick 重复的持续音）单独归为
``kind="overlap"``，它们正是延音/Loop 压缩的目标。
"""

from __future__ import annotations

import collections
import json
import sys
from dataclasses import dataclass, replace
from typing import Dict, List, Optional, Sequence, Tuple

from ..nbs import Song, load_song

Tone = Tuple[int, ...]
Column = Tuple[Tone, ...]


@dataclass
class VariableSegment:
    """相似片段候选，允许两个调用的起点和有效长度不同。

    ``shared_length`` 是从各自起点对齐的共享窗口；尾部不等长部分保留给
    逻辑分支，其中较短一侧在结束后进入空分支。该对象只描述候选，不铺块。
    """

    start_a: int
    start_b: int
    len_a: int
    len_b: int
    shared_length: int
    mismatched: int
    notes_a: int
    notes_b: int
    kind: str = 'variable-similar'

    @property
    def distance(self) -> int:
        return self.start_b - self.start_a

    @property
    def similarity(self) -> float:
        return 1.0 - self.mismatched / self.shared_length if self.shared_length else 0.0

    @property
    def empty_branch_ticks(self) -> int:
        return abs(self.len_a - self.len_b)

    def report(self) -> dict:
        return dict(a=self.start_a, b=self.start_b, len_a=self.len_a,
                    len_b=self.len_b, shared_length=self.shared_length,
                    distance=self.distance, mismatched=self.mismatched,
                    notes_a=self.notes_a, notes_b=self.notes_b,
                    empty_branch_ticks=self.empty_branch_ticks,
                    similarity=round(self.similarity, 3), kind=self.kind)


@dataclass
class Segment:
    """一段重复：``a``、``b`` 两个起点，长度 ``length``（tick）。"""

    start_a: int
    start_b: int
    length: int
    mismatched: int
    notes: int
    kind: str = "repeat"  # repeat / overlap / similar

    @property
    def distance(self) -> int:
        return self.start_b - self.start_a

    @property
    def similarity(self) -> float:
        return 1.0 - self.mismatched / self.length if self.length else 0.0

    @property
    def gained_notes(self) -> int:
        """复用后能省的音符盒数（被复用的那一侧）。"""
        return self.notes

    def report(self) -> dict:
        return {
            "a": self.start_a, "b": self.start_b, "length": self.length,
            "distance": self.distance, "mismatched": self.mismatched,
            "notes": self.notes, "similarity": round(self.similarity, 3),
            "kind": self.kind,
        }


def song_columns(song: Song, *, detailed: bool = False) -> List[Column]:
    """空 tick 是空元组；LR 折叠还需匹配力度、声像和层号。"""
    by_tick: Dict[int, List[Tone]] = collections.defaultdict(list)
    for note in song.notes:
        by_tick[note.tick].append((*note.tone, note.layer) if detailed else note.pitch_key)
    length = max(by_tick, default=-1) + 1
    return [tuple(sorted(by_tick.get(t, ()))) for t in range(length)]


def canonical_song(song: Song):
    """每个 tick 按 (乐器,音高,声像) 重编号，层号仅作同音重数序号。

    层号和力度只决定同音副本的稳定排序，不参与旋律匹配。返回反向映射，
    目标层允许任意跳变，包括重采样后同一层同一时刻的多次发音。
    """
    notes, original = [], {}
    counts = collections.Counter()
    for n in sorted(song.notes, key=lambda n: (n.tick, n.instrument, n.key,
                                              n.panning, n.layer, n.velocity)):
        key = n.tick, n.instrument, n.key, n.panning
        normalized = replace(n, velocity=100, layer=counts[key])
        counts[key] += 1
        notes.append(normalized)
        original[n.tick, (*normalized.tone, normalized.layer)] = (*n.tone, n.layer)
    return replace(song, notes=notes), original


def _notes(columns: Sequence[Column], start: int, length: int) -> int:
    return sum(len(columns[start + k]) for k in range(length))


def discover_candidate_window(columns: Sequence[Column], start_a: int, length_a: int,
                              start_b: int, length_b: int, *, min_shared: int = 1):
    """在两个任意片段中寻找最长的精确共享连续窗口。

    片段可从任意 tick 开始且长度不同；返回共享窗口在两侧的绝对起点、
    片段内偏移，以及共享窗口前后的可变部分。``tail_*`` 长度为 0 时即可
    直接表示空分支。没有达到 ``min_shared`` 的共享窗口时返回 ``None``。
    """
    n = len(columns)
    for name, value in (("start_a", start_a), ("length_a", length_a),
                        ("start_b", start_b), ("length_b", length_b),
                        ("min_shared", min_shared)):
        if type(value) is not int or value < (1 if name.startswith("length") or name == "min_shared" else 0):
            raise ValueError(f"{name} 应为有效整数")
    if start_a + length_a > n or start_b + length_b > n:
        raise ValueError("候选片段超出列范围")

    best = None
    for oa in range(length_a):
        for ob in range(length_b):
            run = 0
            limit = min(length_a - oa, length_b - ob)
            while run < limit and columns[start_a + oa + run] == columns[start_b + ob + run]:
                run += 1
            if run < min_shared:
                continue
            key = (run, -(oa + ob), -oa, -ob)
            if best is None or key > best[0]:
                best = (key, oa, ob, run)
    if best is None:
        return None

    _, oa, ob, shared = best
    prefix_a = oa
    prefix_b = ob
    tail_a = length_a - oa - shared
    tail_b = length_b - ob - shared
    return {
        "starts": [start_a, start_b],
        "lengths": [length_a, length_b],
        "shared": {
            "start_a": start_a + oa,
            "start_b": start_b + ob,
            "offset_a": oa,
            "offset_b": ob,
            "length": shared,
        },
        "prefix_a": {"start": start_a, "length": prefix_a, "empty": prefix_a == 0},
        "prefix_b": {"start": start_b, "length": prefix_b, "empty": prefix_b == 0},
        "tail_a": {"start": start_a + oa + shared, "length": tail_a, "empty": tail_a == 0},
        "tail_b": {"start": start_b + ob + shared, "length": tail_b, "empty": tail_b == 0},
        "shared_notes": _notes(columns, start_a + oa, shared),
    }


# 短名便于候选发现调用；保留显式长名作为自说明 API。
discover_candidate = discover_candidate_window


def _dedupe(segments: List[Segment]) -> List[Segment]:
    """同一对起点只保留最长段；同一段被多个距离命中时保留最佳。"""
    best: Dict[Tuple[int, int], Segment] = {}
    for seg in segments:
        key = (seg.start_a, seg.start_b)
        old = best.get(key)
        if old is None or (seg.length, -seg.mismatched) > (
                old.length, -old.mismatched):
            best[key] = seg
    result = list(best.values())
    result.sort(key=lambda s: (-s.gained_notes, -s.length))
    return result


def find_exact_segments(columns: Sequence[Column], min_len: int = 8,
                        max_distance: Optional[int] = None
                        ) -> List[Segment]:
    """找完全相同的连续段（含重叠的持续音段）。"""
    n = len(columns)
    if n < 2:
        return []
    limit = min(n, max_distance + 1) if max_distance is not None else n
    out: List[Segment] = []
    for d in range(1, limit):
        run_start = -1
        run_len = 0
        for i in range(n - d):
            # 空列相等也算「继续」：每 2 tick 一个音的持续音靠这个才能连成段；
            # 全空段没有信息量，最后用 notes > 0 过滤掉。
            same = columns[i] == columns[i + d]
            if same:
                if run_start < 0:
                    run_start = i
                run_len += 1
                continue
            if run_start >= 0 and run_len >= min_len:
                notes = _notes(columns, run_start + d, run_len)
                if notes:
                    out.append(Segment(
                        run_start, run_start + d, run_len, 0, notes,
                        "overlap" if d < run_len else "repeat"))
            run_start = -1
            run_len = 0
        if run_start >= 0 and run_len >= min_len:
            notes = _notes(columns, run_start + d, run_len)
            if notes:
                out.append(Segment(
                    run_start, run_start + d, run_len, 0, notes,
                    "overlap" if d < run_len else "repeat"))
    return _dedupe(out)


def find_variable_segments(columns: Sequence[Column], min_len: int = 6,
                           tolerance: float = 0.25, max_len: int = 64,
                           max_tail: int = 16, max_pairs: int = 4096) -> List[VariableSegment]:
    """Find exact shared motifs at arbitrary starts with distinct branch tails.

    A posting index over nonempty note-column signatures avoids the old
    lexicographic O(n²) prefix bias. Candidate windows are extended from every
    repeated signature, with each side allowed to keep its own tail length.
    The shared core is exact; ``tolerance`` is reserved for a future scored
    near-match stage rather than reported as a fake similarity percentage.
    """
    from collections import defaultdict
    n = len(columns)
    if min_len < 1 or max_len < min_len or max_tail < 0 or max_pairs < 1:
        raise ValueError('invalid variable segment bounds')
    if not 0 <= tolerance <= 1:
        raise ValueError('tolerance must be in [0,1]')
    postings = defaultdict(list)
    for tick, column in enumerate(columns):
        if column:
            postings[tuple(column)].append(tick)
    # Rare and medium-frequency columns carry more discriminative power;
    # cap each posting list so dense chord patterns cannot monopolize search.
    buckets = [positions for positions in postings.values()
               if 2 <= len(positions) <= 96]
    buckets.sort(key=lambda p: (len(p), p[0]))
    out = []
    seen = set()
    # Share the global budget across signature buckets so one early motif cannot
    # starve later repeated phrases. Rare buckets still get priority, but every
    # bucket receives a deterministic slice of the search budget.
    bucket_budget = max(8, max_pairs // max(1, len(buckets)))
    total_pairs = 0
    for positions in buckets:
        local_pairs = 0
        for ia, a in enumerate(positions):
            for b in positions[ia + 1:]:
                if local_pairs >= bucket_budget or total_pairs >= max_pairs:
                    break
                local_pairs += 1
                total_pairs += 1
                # Extend the exact shared region from an arbitrary matching
                # column, including rests, without requiring equal phrase starts.
                run = 0
                limit = min(max_len, n - a, n - b)
                while run < limit and columns[a + run] == columns[b + run]:
                    run += 1
                if run < min_len:
                    continue
                tail_a = run + max((extra for extra in range(1,
                    min(max_tail, n-a-run)+1) if columns[a+run+extra-1]), default=0)
                tail_b = run + max((extra for extra in range(1,
                    min(max_tail, n-b-run)+1) if columns[b+run+extra-1]), default=0)
                if tail_a == tail_b:
                    continue
                key = (a, b, run, tail_a, tail_b)
                if key in seen:
                    continue
                seen.add(key)
                out.append(VariableSegment(a, b, tail_a, tail_b, run, 0,
                                           _notes(columns, a, tail_a),
                                           _notes(columns, b, tail_b)))
            if local_pairs >= bucket_budget or total_pairs >= max_pairs:
                break
        if total_pairs >= max_pairs:
            break
    out.sort(key=lambda s: (-min(s.notes_a, s.notes_b), -s.shared_length,
                           s.start_a, s.start_b))
    return out


def find_similar_segments(columns: Sequence[Column], min_len: int = 10,
                          tolerance: float = 0.25,
                          min_similarity: float = 0.8,
                          exclude: Sequence[Segment] = (), *,
                          max_len: Optional[int] = None,
                          max_splits: Optional[int] = None
                          ) -> List[Segment]:
    """以相同的非空列为首尾，枚举中间有分歧的非重叠片段。

    每个分歧数只需尝试最早的可用起点。前缀暂时超容差时保留起点，
    因为后面的共享列能拉回比例。共同休止占时间，不算分歧或省音。
    """
    n = len(columns)
    if not 0 <= tolerance <= 1 or not 0 <= min_similarity <= 1:
        raise ValueError("tolerance 和 min_similarity 应在 [0,1] 内")
    known = {(seg.start_a, seg.start_b): seg.length for seg in exclude}
    out = []
    for d in range(max(1, min_len), n - min_len + 1):
        width = min(d, n - d, max_len if max_len is not None else n)
        # 按累计分歧数分组，每组保存 (位置, 之前的共享音符数)。
        groups = collections.OrderedDict()
        mism = notes = splits = 0
        in_split = False
        best = {}
        for i in range(n - d):
            if columns[i] != columns[i + d]:
                mism += 1
                splits += int(not in_split)
                in_split = True
                continue
            in_split = False
            if not columns[i]:
                continue
            while groups:
                key = next(iter(groups))
                starts = groups[key]
                while starts and i - starts[0][0] >= width:
                    starts.popleft()
                if starts and (max_splits is None or splits - starts[0][2] <= max_splits):
                    break
                groups.popitem(last=False)
            # 连续不同的多列只开一次门；相似度仍按不同列数计算。
            groups.setdefault(mism, collections.deque()).append((i, notes, splits))
            notes += len(columns[i])
            for key, starts in groups.items():
                diff = mism - key
                start, before, _ = starts[0]
                length = i - start + 1
                if not diff or length < min_len:
                    break
                if diff / length > tolerance or 1 - diff / length < min_similarity:
                    continue
                if known.get((start, start + d), 0) < length:
                    best[start] = Segment(start, start + d, length, diff,
                                          notes - before, "similar")
        out.extend(best.values())
    return _dedupe(out)


def coverage(segments: Sequence[Segment], ticks: int) -> dict:
    """贪心挑互不重叠的段，估算可复用的 tick / 音符上限。"""
    chosen: List[Segment] = []
    used = [False] * ticks
    covered_notes = 0
    for seg in sorted(segments, key=lambda s: -s.gained_notes):
        span = range(seg.start_b, min(seg.start_b + seg.length, ticks))
        if any(used[i] for i in span):
            continue
        for i in span:
            used[i] = True
        chosen.append(seg)
        covered_notes += seg.gained_notes
    covered_ticks = sum(1 for flag in used if flag)
    return {
        "segments": len(chosen),
        "covered_ticks": covered_ticks,
        "covered_notes": covered_notes,
        "tick_ratio": round(covered_ticks / ticks, 3) if ticks else 0.0,
        "chosen": [seg.report() for seg in chosen[:40]],
    }


def analyze_similar(song: Song, min_len: int = 8,
                    tolerance: float = 0.25) -> dict:
    """一次跑完精确 / 相似 / 覆盖统计，返回可 JSON 化的报告。"""
    columns = song_columns(canonical_song(song)[0], detailed=True)
    ticks = len(columns)
    exact = find_exact_segments(columns, min_len)
    similar = find_similar_segments(columns, min_len + 2, tolerance,
                                    min_similarity=0, exclude=exact)
    exact_notes = sum(seg.gained_notes for seg in exact)
    similar_notes = sum(seg.gained_notes for seg in similar)
    return {
        "ticks": ticks,
        "notes": len(song.notes),
        "exact": [seg.report() for seg in exact[:40]],
        "similar": [seg.report() for seg in similar[:40]],
        "exact_gain_notes": exact_notes,
        "similar_gain_notes": similar_notes,
        "exact_coverage": coverage(exact, ticks),
        "total_coverage": coverage(exact + similar, ticks),
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        print("用法: python -m miaunoteblock.fractal.logic.similar <song.nbs>")
        return 2
    song = load_song(argv[0])
    report = analyze_similar(song)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
