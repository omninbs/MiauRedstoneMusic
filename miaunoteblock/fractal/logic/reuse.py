"""重复片段复用：把相同的窗口提取成模板，主线用抽头按顺序重放。

对应参考项目的 ``M = K (+) S + R``：模板是 kernel，抽头偏移是 scatter。

当前实现是**精确窗口**（同 tick 的音符集合完全相同），
相似但不同的片段留给后续（差异用分支/追加音符处理）。
"""

from __future__ import annotations

import collections
from dataclasses import dataclass, field
from typing import Dict, List, Sequence, Tuple

Coord = Tuple[int, int, int]
Tone = Tuple[int, int]


def signatures(song) -> List[tuple]:
    by: Dict[int, List[Tone]] = collections.defaultdict(list)
    for note in song.notes:
        by[note.tick].append((note.instrument, note.key))
    length = max(by, default=0) + 1
    return [tuple(sorted(by.get(t, []))) for t in range(length)]


@dataclass
class Template:
    """一个重复窗口的内容与出现位置。"""

    content: tuple
    starts: List[int]
    length: int

    @property
    def notes(self) -> int:
        return sum(len(col) for col in self.content)

    @property
    def instances(self) -> int:
        return len(self.starts)


@dataclass
class ReusePlan:
    templates: List[Template]
    covered_ticks: int
    total_ticks: int
    covered_notes: int
    total_notes: int
    linear_blocks: int
    reuse_blocks: int

    @property
    def saved(self) -> int:
        return max(0, self.linear_blocks - self.reuse_blocks)

    def report(self) -> dict:
        return {
            "templates": len(self.templates),
            "instances": sum(t.instances for t in self.templates),
            "covered_ticks": self.covered_ticks,
            "total_ticks": self.total_ticks,
            "coverage": self.covered_ticks / max(1, self.total_ticks),
            "covered_notes": self.covered_notes,
            "total_notes": self.total_notes,
            "linear_blocks": self.linear_blocks,
            "reuse_blocks": self.reuse_blocks,
            "saved_blocks": self.saved,
        }


def plan_reuse(song, window: int = 16, lanes: int = 7) -> ReusePlan:
    """选覆盖最多 tick 的非重叠模板，并估算两种布局的块数。"""
    sig = signatures(song)
    total = len(sig)
    buckets: Dict[tuple, List[int]] = collections.defaultdict(list)
    for start in range(total - window + 1):
        buckets[tuple(sig[start:start + window])].append(start)
    candidates = [Template(content=key, starts=starts, length=window)
                  for key, starts in buckets.items() if len(starts) >= 2]
    candidates.sort(key=lambda t: (-t.instances * t.length, -t.notes))
    used = [False] * total
    chosen: List[Template] = []
    for cand in candidates:
        fresh = [s for s in cand.starts
                 if not any(used[s:s + cand.length])]
        if not fresh:
            continue
        chosen.append(Template(cand.content, fresh, cand.length))
        for s in fresh:
            for t in range(s, s + cand.length):
                used[t] = True
    covered = sum(1 for u in used if u)
    total_notes = sum(len(col) for col in sig)
    covered_notes = sum(len(sig[t]) for t in range(total) if used[t])
    linear_blocks = 3 * total * lanes
    # 关键：主线只需要 **一条时间轴**（每 tick 1 列，最多 3 音），
    # 被模板覆盖的音符不再占用主线；模板各自一条 lane，按抽头触发。
    template_blocks = sum(t.length * 3 for t in chosen)
    taps = 2 * sum(t.instances for t in chosen)
    residual_by_tick = [len(sig[t]) for t in range(total) if not used[t]]
    extra_lanes = 0
    if residual_by_tick:
        peak = max(residual_by_tick)
        extra_lanes = max(0, (peak - 1) // 3)
    reuse_blocks = 3 * total * (1 + extra_lanes) + template_blocks + taps
    return ReusePlan(chosen, covered, total, covered_notes, total_notes,
                     linear_blocks, reuse_blocks)
