"""按 LR 模板能力分解乐谱并输出折叠 NBS，收益为估算，不代表已布线。

* ``LR-Loop-11gt / 14gt``：同层同音连续 tick 重复，按实测表及扩展选型。
* 完全相同的片段用调度器按原起点重复激活，无需分支门。
* 相似段按连续差异区间分支；和弦交集保留一份，差集按激活序号选择。
  门控成本按区间估算，不含调度布线、合流与延迟补偿。
* ``LR2jz`` 是计数器进位，与旋律无关，不在此列。

输出：``<name>_optimized.nbs``（Loop 段只留首音；分支 b 侧共享 tick 删除）
+ ``<name>_decompose.json``（每段模板、共享/分歧位置、节省量、残余）。

* voices：剩余音符按节奏和拟合组合寻找跨层公共声部。每条 events 记录
  [相对 tick, 源签名(乐器,键,力度,声像,层), 后续各次激活的目标层列表]。
  同拍叠音按重数配对，差异音色留在原位，力度和层号由 metadata_patches 恢复。
* nested：每一层只处理上层折叠后的母段和残余。用 replay_lr 从最内层开始
  逐层展开；直接读顶层 branches/loops/voices 只得到第一层，不是完整播放计划。
"""

from __future__ import annotations

import collections
import json
import os
import sys
from dataclasses import dataclass, replace
from typing import Dict, List, Optional, Sequence, Tuple

import pynbs

from ..nbs import NotePoint, Song, load_song, _round_half_up
from .module_plan import plan_modules
from .voices import voice_copies, voice_plans
from .similar import (Segment, canonical_song, find_exact_segments, find_similar_segments,
                      song_columns)

Tone = Tuple[int, int]
#: Loop 的真实能力（`logic/loop.py` 的 Paper 实测表 + 扩展）：
#: 11gt 版覆盖偶数长度 4/6/8/10，14gt 版覆盖奇数长度 7/9/11/13；
#: 更长的长度用 `build_loop_extended` 每对 r4 增加 4 个音。
LOOP_BASES = {"11gt": (4, 6, 8, 10), "14gt": (7, 9, 11, 13)}
LOOP_EXTEND_STEP = 4
LOOP_MIN_NOTES = 4
#: 一个 Loop 的输出里还有 1 个「触发指示音」，不属于环音（见 logic-plan §35）
LOOP_TRIGGER_NOTES = 1
#: 触发链固定延迟（gt），拼整曲时要补偿
LOOP_TRIGGER_OFFSET_GT = 10
#: 每条 Loop 都要一根独立触发链（3 中继器 + 方块 + 按钮 + 支撑）≈ 8 格；
#: 不扣这个成本会把「省 3 个音符盒却多搭 8 格」的亏本 Loop 也算进去
LOOP_TRIGGER_BLOCKS = 8

#: LR1 一级分支的门控方块成本（比较器 + 铜灯 + 两格粉 ≈ 4 格）
GATE_BLOCKS = 4
BLOCKS_PER_NOTE = 2   # 音符盒 + 底座


def loop_plan_for(notes: int) -> Optional[Tuple[str, int, int, int]]:
    """连续 ``notes`` 个音能否用一个 Loop **精确**覆盖。

    返回 ``(version, delay_a, delay_b, extra_pairs)``；不能精确覆盖返回 None。
    例：4→(11gt,1,1,0)、7→(14gt,1,1,0)、14→(11gt,4,4,1)、5→None。
    """
    cover = loop_cover(notes)
    if cover is None:
        return None
    covered, version, delay_a, delay_b, pairs = cover
    if covered != notes:
        return None
    return version, delay_a, delay_b, pairs


def loop_cover(notes: int) -> Optional[Tuple[int, str, int, int, int]]:
    """能覆盖多少个音（允许只覆盖前缀）。

    返回 ``(covered, version, delay_a, delay_b, extra_pairs)``；连 4 音都
    覆盖不了返回 None。这是「次优修正」：L=5 时旧实现直接放弃，现在可以
    用 11gt 的 (1,1) 盖住前 4 音、剩下 1 音留给普通结构。
    """
    if notes < LOOP_MIN_NOTES:
        return None
    best = None
    for version, bases in LOOP_BASES.items():
        for base in bases:
            if base > notes:
                continue
            pairs = (notes - base) // LOOP_EXTEND_STEP
            covered = base + pairs * LOOP_EXTEND_STEP
            if covered < LOOP_MIN_NOTES:
                continue
            key = (covered, -pairs)
            if best is None or key > best[0]:
                delays = _BASE_DELAYS[version][base]
                best = (key, covered, version, delays[0], delays[1], pairs)
    if best is None:
        return None
    _, covered, version, delay_a, delay_b, pairs = best
    return covered, version, delay_a, delay_b, pairs


#: 与 ``logic/loop.py`` 的 ``_TABLE`` 一致（Paper 实测）
_BASE_DELAYS = {
    "11gt": {4: (1, 1), 6: (2, 2), 8: (4, 2), 10: (4, 4)},
    "14gt": {7: (1, 1), 9: (1, 2), 11: (1, 4), 13: (4, 4)},
}


@dataclass
class LoopRun:
    tone: Tone
    start: int
    notes: int              # 环音数（不含触发音）
    template: str           # LR-Loop-11gt / LR-Loop-14gt
    saved_notes: int
    delays: Tuple[int, int] = (1, 1)
    extra_pairs: int = 0    # 扩展对数（每对 +4 音）
    measured: bool = True
    layer: int = 0
    velocity: int = 100
    panning: int = 100

    def report(self) -> dict:
        return {"tone": list(self.tone), "start": self.start,
                "notes": self.notes, "template": self.template,
                "delays": list(self.delays), "extra_pairs": self.extra_pairs,
                "measured": self.measured, "layer": self.layer,
                "velocity": self.velocity, "panning": self.panning,
                "saved_notes": self.saved_notes}


@dataclass
class BranchPlan:
    """两段的共享段 + 分歧点；``a_start``/``b_start`` 是**段起点**。"""

    a_start: int
    b_start: int
    length: int
    shared_offsets: List[int]
    splits: int
    saved_notes: int
    kind: str = "exact"
    regions: Tuple[dict, ...] = ()
    activations: Tuple[int, ...] = ()

    @property
    def prefix_length(self) -> int:
        return self.regions[0]['start'] if self.regions else self.length

    @property
    def gate_cost(self) -> int:
        return self.splits * GATE_BLOCKS

    @property
    def net_blocks(self) -> int:
        return self.saved_notes * BLOCKS_PER_NOTE - self.gate_cost

    def report(self) -> dict:
        return {
            "a": self.a_start, "b": self.b_start, "length": self.length,
            "prefix_start": self.a_start,
            "prefix_length": self.prefix_length,
            "shared_ticks": len(self.shared_offsets),
            "shared_offsets": self.shared_offsets,
            "similarity": len(self.shared_offsets) / self.length,
            "mismatched": self.length - len(self.shared_offsets),
            "activation_ticks": list(self.activations or (self.a_start, self.b_start)),
            "control": "scheduler" if not self.splits else "copper_toggle_ab",
            "regions": list(self.regions),
            "split_offsets": ([self.length] if self.splits and not self.regions else
                              [region['start'] for region in self.regions]),
            "splits": self.splits,
            "gate_cost": self.gate_cost,
            "net_blocks": self.net_blocks,
            "template": ("scheduler" if not self.splits else
                         "LR1" if self.kind == "exact" else "LR1-similar"),
            "kind": self.kind,
            "saved_notes": self.saved_notes,
        }


def find_loop_runs(song: Song, min_notes: int = LOOP_MIN_NOTES, *,
                   normalized: bool = False) -> List[LoopRun]:
    """同音高**连续 tick** run → LR-Loop 片段（长度必须能被模板精确覆盖）。

    `logic/loop.py` 的实测表：11gt 覆盖偶数长度 4/6/8/10，14gt 覆盖奇数
    长度 7/9/11/13，更长的长度用 `build_loop_extended` 每对 r4 加 4 个音。
    所以判定条件是「连续 tick 都有同一个音」，不是「固定间隔重复」。
    """
    if not normalized:
        song, _ = canonical_song(song)
    by_tone = collections.defaultdict(list)
    for note in song.notes:
        by_tone[(note.pitch_key, note.layer, note.velocity, note.panning)].append(note.tick)
    runs: List[LoopRun] = []
    for (tone, layer, velocity, panning), ticks in by_tone.items():
        ticks = sorted(set(ticks))
        if not ticks:
            continue
        chains: List[Tuple[int, int]] = []
        start = prev = ticks[0]
        for tick in ticks[1:]:
            if tick == prev + 1:
                prev = tick
                continue
            chains.append((start, prev))
            start = prev = tick
        chains.append((start, prev))
        for left, right in chains:
            length = right - left + 1
            if length < min_notes:
                continue
            cover = loop_cover(length)
            if cover is None:
                continue
            covered, version, delay_a, delay_b, pairs = cover
            saved = covered - 1
            # 扣掉触发链成本：省下的音符盒（每个 2 格）必须盖过触发链
            if saved * BLOCKS_PER_NOTE - LOOP_TRIGGER_BLOCKS <= 0:
                continue
            runs.append(LoopRun(tone, left, covered, f"LR-Loop-{version}",
                                 saved, (delay_a, delay_b), pairs, True,
                                 layer, velocity, panning))
    runs.sort(key=lambda r: (-r.saved_notes, r.start))
    return runs


def loop_capacity(limit: int = 32) -> List[dict]:
    """可被 Loop 精确覆盖的长度表（供 CLI/报告）。"""
    table = []
    for notes in range(LOOP_MIN_NOTES, limit + 1):
        plan = loop_plan_for(notes)
        if plan is None:
            continue
        version, delay_a, delay_b, pairs = plan
        table.append({"notes": notes, "template": f"LR-Loop-{version}",
                      "delays": [delay_a, delay_b], "extra_pairs": pairs})
    return table


def _notes_at(columns: Sequence[Tuple], start: int,
              offsets: Sequence[int]) -> int:
    return sum(len(columns[start + k]) for k in offsets)


def find_branch_plans(song: Song, min_prefix: int = 4,
                      max_prefix: int = 64) -> List[BranchPlan]:
    """共享前缀 ≥ ``min_prefix`` 且两侧尾部不同 → 精确 LR1 分支。"""
    if max_prefix < min_prefix:
        raise ValueError("max_prefix 不能小于 min_prefix")
    columns = song_columns(canonical_song(song)[0], detailed=True)
    segments: List[Segment] = find_exact_segments(columns, min_prefix)
    plans: List[BranchPlan] = []
    for seg in segments:
        if seg.kind != "repeat":
            continue
        tail_a = seg.start_a + seg.length
        tail_b = seg.start_b + seg.length
        if tail_a >= len(columns) or tail_b >= len(columns):
            continue
        # 尾部必须「有内容且不同」，否则这不是分歧点
        if not columns[tail_a] or not columns[tail_b]:
            continue
        if columns[tail_a] == columns[tail_b]:
            continue
        length = min(seg.length, max_prefix)
        offsets = list(range(length))
        plans.append(BranchPlan(tail_a - length, tail_b - length, length,
                                offsets, 1,
                                _notes_at(columns, tail_a - length, offsets)))
    plans.sort(key=lambda p: -p.net_blocks)
    return plans


def _schedules(columns, min_len):
    """按相同源区间归组。周期重叠时截到一个周期，保留不等距的激活点。"""
    groups = collections.defaultdict(set)
    for seg in find_exact_segments(columns, min_len):
        width = min(seg.length, seg.distance)
        if width < min_len:
            continue
        a = seg.start_a
        end = a + width
        while a < end and not columns[a]:
            a += 1
        while end > a and not columns[end - 1]:
            end -= 1
        if end - a < min_len:
            continue
        # 连续同音交给专用 Loop，不拆成若干调度段。
        if len(columns[a]) == 1 and all(columns[i] == columns[a] for i in range(a + 1, end)):
            continue
        # 对角线长于周期时，它证明后续各个完整周期也都相等。
        for shift in range(seg.distance, seg.length + seg.distance - width + 1, seg.distance):
            groups[a, end - a].add(a + shift)
    for (a, length), others in groups.items():
        starts = [a]
        for b in sorted(others):
            if b >= starts[-1] + length:
                starts.append(b)
        offsets = list(range(length))
        yield BranchPlan(a, starts[1], length, offsets, 0,
                         _notes_at(columns, a, offsets) * (len(starts) - 1),
                         activations=tuple(starts))


def _regions(columns, seg):
    """零基半开区间。每列单独取多重集交集，避免折掉另一层或额外叠音。"""
    regions = []
    k = 0
    while k < seg.length:
        if columns[seg.start_a + k] == columns[seg.start_b + k]:
            k += 1
            continue
        start = k
        rows = []
        while k < seg.length:
            a, b = columns[seg.start_a + k], columns[seg.start_b + k]
            if a == b:
                break
            left, right = collections.Counter(a), collections.Counter(b)
            rows.append({'offset': k, 'shared': list((left & right).elements()),
                         'a_only': list((left - right).elements()),
                         'b_only': list((right - left).elements())})
            k += 1
        na = sum(len(row['a_only']) for row in rows)
        nb = sum(len(row['b_only']) for row in rows)
        if not na or not nb:
            kind = 'supplement'
        elif len(rows) == na == nb == 1:
            kind = 'replace'
        else:
            kind = 'logic'
        control = {'logic': 'select_ab', 'replace': 'torch_hold_and_replace',
                   'supplement': 'enable_a' if na else 'enable_b'}[kind]
        regions.append({'start': start, 'end': k, 'kind': kind, 'rows': rows,
                        'control': control,
                        'merge': 'LR9_observer' if kind == 'logic' and k < seg.length else None})
    return tuple(regions)


def _pair_plan(columns, seg):
    regions = _regions(columns, seg)
    same = [k for k in range(seg.length)
            if columns[seg.start_a + k] == columns[seg.start_b + k]]
    shared_notes = _notes_at(columns, seg.start_a, same)
    shared_notes += sum(len(row['shared']) for r in regions for row in r['rows'])
    return BranchPlan(seg.start_a, seg.start_b, seg.length, same,
                      len(regions), shared_notes, 'similar' if regions else 'exact', regions)


def compare_lr_segments(song: Song, a: int, b: int, length: int) -> BranchPlan:
    """指定乐句边界时逐列比较，包括首尾差异；不作收益或相似度筛选。"""
    columns = song_columns(canonical_song(song)[0], detailed=True)
    if a < 0 or length < 1 or a + length > b or b + length > len(columns):
        raise ValueError('需要两个按时间排序、不重叠且在乐谱内的等长片段')
    return _pair_plan(columns, Segment(a, b, length, 0, 0))


def find_similar_branch_plans(song: Song, min_len: int = 6,
                              tolerance: float = 0.2,
                              max_splits: int = 4, *, normalized: bool = False) -> List[BranchPlan]:
    """按差异 tick 比例筛选；max_splits 只限制连续分歧区间数。"""
    if not normalized:
        song, _ = canonical_song(song)
    columns = song_columns(song, detailed=True)
    segments = find_similar_segments(columns, min_len, tolerance,
                                     min_similarity=0, max_len=64,
                                     max_splits=max_splits)
    plans: List[BranchPlan] = []
    for seg in segments:
        plan = _pair_plan(columns, seg)
        if plan.net_blocks > 0:
            plans.append(plan)
    plans.sort(key=lambda p: -p.net_blocks)
    return plans


def _analyze_level(song: Song, min_loop: int, min_prefix: int, min_similar: int,
                   tolerance: float, *, tick_rate: float, cross_layer: bool,
                   link_cost: int = 0) -> dict:
    """汇总 LR 可利用片段与节省量。

    先筛掉无收益方案，再贪心优先覆盖更多可复用音符；同等覆盖取净收益高者。
    这样短公共子串不会仅因不需要门控而截断完整的相似乐句。
    """
    original = None
    if cross_layer:
        song, original = canonical_song(song)
    columns = song_columns(song, detailed=True)
    loops = find_loop_runs(song, min_loop, normalized=True)
    if min_prefix < 1 or min_similar < 1:
        raise ValueError('片段最短长度必须为正数')
    exact_plans = list(_schedules(columns, min_prefix))
    similar_plans = find_similar_branch_plans(song, min_similar, tolerance, normalized=True)

    candidates = []
    for run in loops:
        net = run.saved_notes * BLOCKS_PER_NOTE - LOOP_TRIGGER_BLOCKS
        candidates.append((net, 0, "loop", run))
    for plan in exact_plans + similar_plans:
        candidates.append((plan.net_blocks, 1, "branch", plan))
    candidates.sort(key=lambda item: (-item[3].saved_notes, -item[0], item[1],
                                      -getattr(item[3], 'length', 0)))

    # LR1 是双路门控；源段和复用段都要预留，避免源音又被别的计划删掉。
    used = set()
    kept_loops: List[LoopRun] = []
    branches: List[dict] = []
    saved_branch = 0
    for net, _order, kind, obj in candidates:
        if net <= link_cost:
            continue
        if kind == "loop":
            signature = (*obj.tone, obj.velocity, obj.panning, obj.layer)
            slots = {(obj.start + k, signature) for k in range(obj.notes)}
            if not used.isdisjoint(slots):
                continue
            kept_loops.append(obj)
        else:
            starts = obj.activations or (obj.a_start, obj.b_start)
            slots = {(start + k, tone) for start in starts
                     for k in range(obj.length) for tone in columns[start + k]}
            if not used.isdisjoint(slots):
                continue
            branches.append(obj.report())
            saved_branch += obj.saved_notes
        used.update(slots)

    saved_loop = sum(run.saved_notes for run in kept_loops)
    loop_net = sum(run.saved_notes * BLOCKS_PER_NOTE - LOOP_TRIGGER_BLOCKS
                   for run in kept_loops)
    branch_net = sum(item["net_blocks"] for item in branches)
    total = len(song.notes)
    voices, rhythm = (voice_plans(song, columns, used, min_prefix, tick_rate)
                      if cross_layer else ([], {}))
    voices = [v for v in voices if v['net_blocks'] > link_cost]
    saved_voice = sum(p['saved_notes'] for p in voices)
    saved = saved_loop + saved_branch + saved_voice
    report = {
        'rhythm': rhythm, 'voices': voices, 'voice_plans': len(voices),
        'saved_voice_notes': saved_voice,
        "song": song.path,
        "ticks": len(columns),
        "notes": total,
        "loops": [run.report() for run in kept_loops],
        "branches": branches,
        "loop_runs": len(kept_loops),
        "branch_plans": len(branches),
        "exact_branch_plans": len([b for b in branches
                                   if b["kind"] == "exact"]),
        "similar_branch_plans": len([b for b in branches
                                     if b["kind"] == "similar"]),
        "saved_loop_notes": saved_loop,
        "saved_branch_notes": saved_branch,
        "saved_notes": saved,
        "net_blocks": loop_net + branch_net + sum(p['net_blocks'] for p in voices),
        "saved_ratio": round(saved / total, 4) if total else 0.0,
    }
    if original is not None:
        _restore_metadata(report, columns, original)
    return report


def _restore_metadata(report, columns, original):
    """把逻辑副本号换回真实层。只记录目标与默认播放之间的元数据差异。"""
    patches = []

    def copy(src, dst, tone):
        source = original[src, tone]
        target = original[dst, tone]
        if source != target:
            patches.append([dst, list(source), target[2], target[4]])

    for run in report['loops']:
        t = run['start']
        tone = (*run['tone'], run['velocity'], run['panning'], run['layer'])
        for k in range(1, run['notes']):
            copy(t, t+k, tone)
        run['velocity'], run['layer'] = original[t, tone][2::2]
    for plan in report['branches']:
        a, *starts = plan['activation_ticks']
        for b in starts:
            for k in plan['shared_offsets']:
                for tone in columns[a+k]:
                    copy(a+k, b+k, tone)
        for region in plan['regions']:
            for row in region['rows']:
                k = row['offset']
                for tone in row['shared']:
                    copy(a+k, plan['b']+k, tone)
                for key in ('a_only', 'b_only', 'shared'):
                    tick = (plan['b'] if key == 'b_only' else a) + k
                    row[key] = [original[tick, tone] for tone in row[key]]
    for plan in report['voices']:
        a, *starts = plan['activation_ticks']
        for event in plan['events']:
            k, source, layers = event
            event[1] = list(original[a+k, tuple(source)])
            for i, (b, layer) in enumerate(zip(starts, layers, strict=True)):
                # 同音副本不一定与目标的序号相同，取实际配对的目标。
                target = original[b+k, (*source[:-1], layer)]
                layers[i] = target[-1]
                if event[1][2] != target[2]:
                    patches.append([b+k, [*event[1][:-1], target[-1]], target[2], target[-1]])
    report['metadata_patches'] = patches
    report['match_fields'] = ['instrument', 'key', 'panning', 'multiplicity']


def _level_fold(report: dict, columns: Sequence[Tuple]) -> collections.Counter:
    """按重采样 tick 和完整音符签名计删除配额，保留碰撞的多余音。"""
    folded = collections.Counter(dst for _, dst in voice_copies(report.get('voices', [])))
    for item in report["loops"]:
        tone = (*item["tone"], item["velocity"], item["panning"], item["layer"])
        for k in range(1, item["notes"]):
            folded[item["start"] + k, tone] += 1
    for item in report["branches"]:
        for start in item.get('activation_ticks', [item['a'], item['b']])[1:]:
            for k in item['shared_offsets']:
                for tone in columns[item['a'] + k]:
                    folded[start + k, tone] += 1
            for region in item.get('regions', []):
                for row in region['rows']:
                    for tone in row['shared']:
                        folded[start + row['offset'], tuple(tone)] += 1
    for tick, expected, velocity, layer in report.get('metadata_patches', []):
        folded[tick, tuple(expected)] -= 1
        inst, key, _, pan, _ = expected
        folded[tick, (inst, key, velocity, pan, layer)] += 1
    if any(count < 0 for count in folded.values()):
        raise ValueError('LR 元数据映射与共享音符不一致')
    return +folded


def _subtract(columns, removed):
    """按多重集折叠，不压紧时间轴。后层不得再次读取已折叠的音。"""
    remaining = removed.copy()
    result = []
    for t, col in enumerate(columns):
        kept = []
        for tone in col:
            if remaining[t, tone]:
                remaining[t, tone] -= 1
            else:
                kept.append(tone)
        result.append(tuple(kept))
    if remaining.total():
        raise ValueError('LR 重复占用或目标音符缺失')
    return result


def _fold_map(report, columns):
    total = collections.Counter()
    for level in (report, *report.get('nested', [])):
        delta = _level_fold(level, columns)
        columns = _subtract(columns, delta)
        total.update(delta)
    return total


def _as_song(template, columns):
    return replace(template, notes=[NotePoint(t, *tone) for t, col in enumerate(columns)
                                    for tone in col])


def replay_lr(kept: Song, report: dict) -> Song:
    """仅用折叠曲和计划逆序展开。每层先恢复元数据，再将结果交给外层。"""
    columns = list(song_columns(kept, detailed=True))
    columns.extend([()] * (report['ticks'] - len(columns)))
    if sum(map(len, columns)) != report['notes'] - report['saved_notes']:
        raise ValueError('LR 折叠输入数量不匹配')
    for level in reversed((report, *report.get('nested', []))):
        # 一个源音可激活多次，只按每个模块的首份占用检查。
        needed = collections.Counter()
        for v in level['voices']:
            needed.update((v['activation_ticks'][0]+k, tuple(n)) for k, n, _ in v['events'])
        for run in level['loops']:
            needed[run['start'], (*run['tone'], run['velocity'], run['panning'], run['layer'])] += 1
        for branch in level['branches']:
            for region in branch['regions']:
                for row in region['rows']:
                    needed.update((branch['a'] + row['offset'], tuple(n)) for n in row['shared'])
        if any(columns[t].count(n) < count for (t, n), count in needed.items()):
            raise ValueError('LR 子模块缺少源音符')
        delta = _level_fold(level, columns)
        if delta.total() != level.get('level_saved_notes', level['saved_notes']):
            raise ValueError('LR 展开数量不匹配')
        additions = collections.defaultdict(list)
        for t, tone in delta.elements():
            additions[t].append(tone)
        for t, notes in additions.items():
            columns[t] = tuple(sorted((*columns[t], *notes)))
    return _as_song(kept, columns)


def analyze_lr(song: Song, min_loop: int = LOOP_MIN_NOTES, min_prefix: int = 4,
               min_similar: int = 6, tolerance: float = 0.2, *, tick_rate: float = 10.0,
               cross_layer: bool = True, max_depth: int = 3, module_source=None) -> dict:
    """外层先选大段，再从保留的源段与残余音中抽取子模块。深度 1 为原单层模式。

    nested 按折叠顺序存放；每层的分项统计只描述本层，顶层 saved_notes、
    saved_ratio 和 net_blocks 为累计值。每个子模块预留一次额外门控成本。
    """
    if max_depth < 1:
        raise ValueError('max_depth 必须为正数')

    def plan(s, cost=0):
        return _analyze_level(s, min_loop, min_prefix, min_similar, tolerance,
                              tick_rate=tick_rate, cross_layer=cross_layer, link_cost=cost)

    root = level = plan(song)
    nested = []
    columns = song_columns(song, detailed=True)
    for _ in range(1, max_depth if cross_layer else 1):
        if not level['saved_notes']:
            break
        columns = _subtract(columns, _level_fold(level, columns))
        if sum(map(len, columns)) < 6:
            break
        child = plan(_as_song(song, columns), GATE_BLOCKS)
        cost = GATE_BLOCKS * (child['branch_plans'] + child['voice_plans'] + child['loop_runs'])
        if child['net_blocks'] <= cost:
            break
        child['link_cost'] = cost
        nested.append(child)
        level = child
    root['nested'] = nested
    root['level_saved_notes'] = root['saved_notes']
    root['saved_nested_notes'] = sum(v['saved_notes'] for v in nested)
    root['saved_notes'] += root['saved_nested_notes']
    root['net_blocks'] += sum(v['net_blocks'] - v['link_cost'] for v in nested)
    root['saved_ratio'] = round(root['saved_notes'] / root['notes'], 4) if root['notes'] else 0.0
    # 模块分解独立于旧折叠树，收益不重复累计。异网格时只使用原谱候选。
    seeds = [(b['activation_ticks'], b['length']) for b in root['branches']]
    if module_source is not None and tick_rate != song.tempo:
        seeds = []
    root['module_plan'] = plan_modules(song if module_source is None else module_source,
                                       seeds=seeds)
    return root


def optimize_song(path: str, out_dir: Optional[str] = None,
                  min_loop: int = LOOP_MIN_NOTES, min_prefix: int = 4,
                  min_similar: int = 6, tolerance: float = 0.2,
                  tick_rate: Optional[float] = None, *, max_depth: int = 3) -> dict:
    """默认按原谱分解。显式 tick_rate 仅对旧折叠树使用重采样。

    module_plan 始终基于未过滤的原始 NBS，独立验证全部音符和附属属性。
    """
    path = os.fspath(path)
    raw = load_song(path, native_ticks=True)
    song = raw if tick_rate is None else load_song(path, tick_rate=tick_rate)
    rate = raw.tempo if tick_rate is None else tick_rate
    scale = rate / raw.tempo
    report = analyze_lr(song, min_loop, min_prefix, min_similar, tolerance,
                        tick_rate=rate, max_depth=max_depth, module_source=pynbs.read(path))
    columns = song_columns(song, detailed=True)
    folded = _fold_map(report, columns)
    kept: List[NotePoint] = []
    for note in raw.notes:
        slot = (_round_half_up(note.tick * scale), (*note.tone, note.layer))
        if folded[slot]:
            folded[slot] -= 1
            continue
        kept.append(note)
    if folded.total() or len(raw.notes) - len(kept) != report["saved_notes"]:
        raise ValueError("LR 折叠数量与分解计划不一致")
    name = os.path.splitext(os.path.basename(path))[0]
    out_dir = out_dir or os.path.dirname(os.path.abspath(path))
    os.makedirs(out_dir, exist_ok=True)
    nbs_path = os.path.join(out_dir, f"{name}_optimized.nbs")
    json_path = os.path.join(out_dir, f"{name}_decompose.json")
    _write_nbs(kept, raw, nbs_path)
    report.update({
        "source": os.path.abspath(path),
        "optimized_nbs": os.path.abspath(nbs_path),
        "decompose_json": os.path.abspath(json_path),
        "written_notes": len(kept),
        "folded_notes": len(raw.notes) - len(kept),
        "optimized_ratio": round(len(kept) / len(raw.notes), 4)
        if raw.notes else 0.0,
    })
    with open(json_path, "w", encoding="utf-8") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
    return report


def _ascii(text: str, fallback: str = "MiauOptimized") -> str:
    """NBS 头字段按 cp1252 写，中文会抛 UnicodeEncodeError，先降级 ASCII。"""
    cleaned = "".join(ch if ord(ch) < 128 else "_" for ch in text).strip("_")
    return cleaned or fallback


def _write_nbs(notes: Sequence[NotePoint], song: Song, path: str) -> None:
    out = pynbs.new_file(
        song_name=_ascii(os.path.splitext(os.path.basename(path))[0]),
        song_author="MiauRedstoneMusic",
        original_author="",
        description="LR-optimized (loop / branch folding)",
        tempo=float(song.tempo or 10.0),
        loop=False,
    )
    for note in sorted(notes, key=lambda n: (n.tick, n.layer, n.key)):
        out.notes.append(pynbs.Note(
            tick=int(note.tick), layer=int(note.layer),
            instrument=int(note.instrument), key=int(note.key),
            velocity=int(note.velocity), panning=int(note.panning)))
    out.save(path, version=5)


def main(argv: Optional[Sequence[str]] = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        print("用法: python -m miaunoteblock.fractal.logic.lr_fit "
              "<song.nbs> [输出目录]")
        return 2
    out_dir = argv[1] if len(argv) > 1 else None
    report = optimize_song(argv[0], out_dir)
    summary = {k: report[k] for k in (
        "ticks", "notes", "loop_runs", "branch_plans",
        "exact_branch_plans", "similar_branch_plans", "saved_loop_notes",
        "saved_branch_notes", "saved_notes", "saved_ratio", "written_notes",
        "voice_plans", "saved_voice_notes", "folded_notes", "optimized_nbs", "decompose_json")}
    modules = report['module_plan']
    summary['module_plan'] = {k: modules[k] for k in (
        'clock', 'ticks', 'notes', 'candidate_status', 'saved_notes',
        'estimated_net_blocks', 'filter_delay_gt', 'minimum_lead_gt', 'verification')}
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
