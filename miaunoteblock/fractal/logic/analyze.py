"""把一首歌拆成「周期 + 变体」并做单分歧点的精确选择。

分析对象是重采样后的 ``Song``（10 tick/s）。核心概念：

* **周期 P**：同一段旋律每 P 个歌曲 tick 重复一次；
* **轮次**：第 r 轮覆盖 ``[r*P, (r+1)*P)``；
* **变体**：同一 phase（轮内相对 tick）在不同轮次可能不同。

当前实现是一个可验证的垂直切片：选择周期 → 找最长共享前缀 →
在分歧点把轮次分组 → 用成本模型比较「共享」与「分裂」。
多级分歧（变体树）由 ``optimize`` 扩展。
"""

from __future__ import annotations

import collections
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from ..nbs import NotePoint, Song, load_song

Tone = Tuple[int, int]
Column = List[Tone]
Seq = List[Column]


@dataclass
class Variant:
    """一轮的内容（每个 phase 一列音符）。"""

    rounds: List[int]
    seq: Seq

    @property
    def signature(self) -> tuple:
        return tuple(tuple(column) for column in self.seq)


@dataclass
class SplitPlan:
    """单分歧点方案：共享前缀 + 最多两个尾部变体。"""

    period: int
    rounds: int
    split_tick: int
    shared_prefix: Seq
    variants: List[Variant]
    shared_notes: int
    variant_notes: int
    gate_blocks: int
    linear_notes: int
    saved_note_blocks: int
    feasible: bool
    reason: str = ""

    def report(self) -> dict:
        return {
            "period": self.period,
            "rounds": self.rounds,
            "split_tick": self.split_tick,
            "variants": len(self.variants),
            "shared_notes": self.shared_notes,
            "variant_notes": self.variant_notes,
            "linear_notes": self.linear_notes,
            "saved_note_blocks": self.saved_note_blocks,
            "gate_blocks": self.gate_blocks,
            "feasible": self.feasible,
            "reason": self.reason,
        }


def song_columns(song: Song, period: int, rounds: int
                 ) -> List[Seq]:
    """按轮次切出 ``rounds`` 个长度为 ``period`` 的列序列。

    每列只保留前 3 个同 tick 音符（一个音符列最多 3 个）；
    多出来的音在报告里记为溢出，当前版本不自动分 lane。
    """
    by_tick: Dict[int, List[Tone]] = collections.defaultdict(list)
    for note in song.notes:
        by_tick[note.tick].append((note.instrument, note.key))
    result: List[Seq] = []
    for r in range(rounds):
        seq: Seq = []
        for phase in range(period):
            tones = sorted(by_tick.get(r * period + phase, []))
            seq.append(tones[:3])
        result.append(seq)
    return result


def _count_notes(seq: Sequence[Column]) -> int:
    return sum(len(col) for col in seq)


def _column_cost(column: Column) -> int:
    """一列音符的方块数：中继器 + 每个音符盒 + 底座。"""
    return 2 + 2 * max(1, len(column))


def plan_single_split(seqs: Sequence[Seq], period: int,
                      gate_blocks: int = 10) -> SplitPlan:
    """在最长共享前缀之后，把轮次按尾部签名分组。

    只接受「前缀对所有轮次逐 tick 完全相同」的切分点；这保证共享链
    真的可以共用。尾部按签名分组，组数 > 2 时标记为不可行（当前
    模板只实现了 1–2 个分支）。
    """
    if not seqs:
        raise ValueError("seqs 不能为空")
    rounds = len(seqs)
    length = len(seqs[0])
    best: Optional[SplitPlan] = None
    for split in range(0, length + 1):
        prefix = seqs[0][:split]
        if any(seq[:split] != prefix for seq in seqs[1:]):
            break
        groups: Dict[tuple, List[int]] = collections.defaultdict(list)
        for index, seq in enumerate(seqs):
            groups[seq[split:].__repr__()].append(index)
        variants = [Variant(sorted(indices), seqs[indices[0]][split:])
                    for _, indices in sorted(groups.items(),
                                             key=lambda item: item[1])]
        shared = _count_notes(prefix)
        variant_notes = sum(_count_notes(v.seq) for v in variants)
        gates = max(0, len(variants) - 1) * gate_blocks
        linear = shared * rounds + sum(
            _count_notes(seq[split:]) for seq in seqs)
        saved = linear - (shared + variant_notes + gates)
        candidate = SplitPlan(
            period=period, rounds=rounds, split_tick=split,
            shared_prefix=prefix, variants=variants,
            shared_notes=shared, variant_notes=variant_notes,
            gate_blocks=gates, linear_notes=linear,
            saved_note_blocks=saved,
            feasible=len(variants) <= 2,
            reason="" if len(variants) <= 2 else "分支超过 2 组")
        if best is None or candidate.saved_note_blocks > best.saved_note_blocks:
            best = candidate
    assert best is not None
    return best


def period_candidates(song: Song, min_period: int = 8,
                      top: int = 10) -> List[Tuple[int, float]]:
    """按「整列签名」自相关选周期：同 tick 的音符集合完全一致才算匹配。

    返回 ``[(period, score)]``，score 是匹配上的音符总数（越大约好）。
    """
    by_tick: Dict[int, List[Tone]] = collections.defaultdict(list)
    for note in song.notes:
        by_tick[note.tick].append((note.instrument, note.key))
    length = max(by_tick, default=0) + 1
    signs = [tuple(sorted(by_tick.get(t, []))) for t in range(length)]
    scores: List[Tuple[int, float]] = []
    for period in range(min_period, length // 2 + 1):
        matched = 0
        for t in range(length - period):
            if signs[t] and signs[t] == signs[t + period]:
                matched += len(signs[t])
        if matched:
            scores.append((period, matched))
    scores.sort(key=lambda item: -item[1])
    return scores[:top]


def analyze_song(song: Song, max_period: int = 64,
                 min_rounds: int = 2) -> dict:
    """给一首歌选一个周期并给出单分歧点方案（供 CLI/报告用）。"""
    # 用 tick 多重集做自相关：同一 (instrument,key) 在不同 tick 的配对。
    by_tone: Dict[Tone, List[int]] = collections.defaultdict(list)
    for note in song.notes:
        by_tone[(note.instrument, note.key)].append(note.tick)
    support: collections.Counter = collections.Counter()
    for ticks in by_tone.values():
        ticks = sorted(ticks)
        for i, left in enumerate(ticks):
            for right in ticks[i + 1:]:
                delta = right - left
                if 2 <= delta <= max_period:
                    support[delta] += 1
    candidates = [p for p, _ in period_candidates(song)]
    best = None
    total_ticks = max((n.tick for n in song.notes), default=0) + 1
    for period in candidates:
        rounds = total_ticks // period
        if rounds < min_rounds:
            continue
        seqs = song_columns(song, period, rounds)
        plan = plan_single_split(seqs, period)
        if not plan.feasible or plan.saved_note_blocks <= 0:
            continue
        if best is None or plan.saved_note_blocks > best[1].saved_note_blocks:
            best = (period, plan, seqs)
    if best is None:
        return {
            "error": "整首没有可用的单分歧点循环（需要至少 2 轮、共享前缀、"
                     "<=2 个变体）",
            "ticks": total_ticks,
            "candidates": period_candidates(song),
        }
    period, plan, seqs = best
    return {
        "ticks": total_ticks,
        "period": period,
        "rounds": plan.rounds,
        "plan": plan,
        "seqs": seqs,
        "report": plan.report(),
        "candidates": period_candidates(song),
    }


def load_and_analyze(path: str) -> dict:
    return analyze_song(load_song(path))


# ── 局部重复段（不要求整首循环） ─────────────────────────────

@dataclass
class Repeat:
    """两个时间段的配对；``diff_ticks`` 是内容不同的 phase。"""

    start_a: int
    start_b: int
    length: int
    identical_ticks: int
    diff_ticks: List[int]
    notes_a: int
    notes_b: int

    @property
    def reuse_notes(self) -> int:
        """相同 phase 上的音符数：TEC/抽头复用时能省的音符盒上限。"""
        return self.identical_notes

    @property
    def identical_notes(self) -> int:
        return self.notes_a + self.notes_b - 2 * self.diff_note_count

    def __post_init__(self) -> None:
        # diff_ticks 是「有差异的 phase」，具体差异音符数在上层填充
        if not hasattr(self, "diff_note_count"):
            self.diff_note_count = 0

    def report(self) -> dict:
        return {
            "a": self.start_a, "b": self.start_b, "length": self.length,
            "identical_ticks": self.identical_ticks,
            "diff_ticks": self.diff_ticks,
            "notes_a": self.notes_a, "notes_b": self.notes_b,
            "similarity": (self.length - len(self.diff_ticks)) / self.length,
        }


def _signs(song: Song) -> List[tuple]:
    by_tick: Dict[int, List[Tone]] = collections.defaultdict(list)
    for note in song.notes:
        by_tick[note.tick].append((note.instrument, note.key))
    length = max(by_tick, default=0) + 1
    return [tuple(sorted(by_tick.get(t, []))) for t in range(length)]


def find_repeats(song: Song, seed: int = 6, min_len: int = 12,
                 max_diff_ratio: float = 0.25,
                 max_pairs: int = 400) -> List[Repeat]:
    """找「开头/大段相同、局部不同」的片段对。

    做法：先用 ``seed`` 个 tick 的完全相同的窗口做种子，再向两侧做
    带容差扩展（不同 tick 的比例不超过 ``max_diff_ratio``）。
    这是纯 Python 的近似实现，用于报告与后续 DP 的候选生成。
    """
    signs = _signs(song)
    total = len(signs)
    buckets: Dict[tuple, List[int]] = collections.defaultdict(list)
    for i in range(total - seed + 1):
        buckets[tuple(signs[i:i + seed])].append(i)
    seen = set()
    repeats: List[Repeat] = []
    pairs = 0
    for starts in buckets.values():
        if len(starts) < 2:
            continue
        starts = starts[:8]
        for i in range(len(starts)):
            for j in range(i + 1, len(starts)):
                a0, b0 = starts[i], starts[j]
                if b0 - a0 < seed:
                    continue
                pairs += 1
                if pairs > max_pairs:
                    break
                # 向右带容差扩展
                a, b = a0, b0
                length = seed
                diffs: List[int] = []
                while a + length < total and b + length < total:
                    if signs[a + length] == signs[b + length]:
                        length += 1
                        continue
                    if (len(diffs) + 1) / (length + 1) > max_diff_ratio:
                        break
                    diffs.append(length)
                    length += 1
                # 向左扩展（只接受完全相同，避免把两个不同开头硬拼）
                while a > 0 and b > 0 and signs[a - 1] == signs[b - 1]:
                    a -= 1
                    b -= 1
                    length += 1
                if length < min_len:
                    continue
                key = (a, b, length)
                if key in seen:
                    continue
                seen.add(key)
                notes_a = sum(len(signs[a + k]) for k in range(length))
                notes_b = sum(len(signs[b + k]) for k in range(length))
                repeats.append(Repeat(a, b, length,
                                      length - len(diffs), diffs,
                                      notes_a, notes_b))
            if pairs > max_pairs:
                break
        if pairs > max_pairs:
            break
    repeats.sort(key=lambda r: (-(r.length - len(r.diff_ticks)),
                                -r.reuse_notes))
    return repeats[:40]


def repeat_report(path: str) -> dict:
    song = load_song(path)
    repeats = find_repeats(song)
    return {
        "song": path,
        "ticks": max((n.tick for n in song.notes), default=0) + 1,
        "notes": len(song.notes),
        "repeats": [r.report() for r in repeats],
    }


def columns_from_song(song: Song) -> List[Column]:
    """整首按 tick 切成列（每列最多 3 个同 tick 音符）。"""
    by_tick: Dict[int, List[Tone]] = collections.defaultdict(list)
    for note in song.notes:
        by_tick[note.tick].append((note.instrument, note.key))
    length = max(by_tick, default=0) + 1
    return [sorted(by_tick.get(t, []))[:3] for t in range(length)]
