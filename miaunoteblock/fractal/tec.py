"""平移等价类（TEC）分解：找重复、量化可合并的音符。

参考 ``nbs-fractal/src/analysis.rs`` 与 ``analysis/reuse.rs``：

- 把歌曲看成 ``(tick, tone)`` 平面上的点集；
- 自相关给出每个时间偏移的匹配音符数；
- AP 家族（``{0,d,2d,...}``）按深度优先拆层，每层是一个
  ``kernel ⊕ scatter``：一个“音符头形”在若干偏移处重复；
- ``reuse = |kernel| × (|scatter|-1)``，``coverage`` 是它覆盖的音符数。

红石实现有一个物理限制：延迟线是布尔信号，若多个重放脉冲的间隔小于
kernel 的时间跨度，脉冲会在链上合并成持续高电平。因此这里额外报告
``span`` 与 ``min_gap``，并给出 ``feasible = span <= min_gap``，作为
能否共用一条播放线的判据。
"""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Dict, Iterable, List, Optional, Tuple

Tone = Tuple[int, int]
Point = Tuple[int, Tone]


def plane_from_notes(notes: Iterable) -> Counter:
    """``(tick, (instrument, key))`` 多重集。"""
    return Counter((note.tick, (note.instrument, note.key)) for note in notes)


def autocorrelation(plane: Counter) -> Counter:
    """每个正时间偏移的匹配音符数上界。"""
    by_tone: Dict[Tone, Counter] = defaultdict(Counter)
    for (tick, tone), count in plane.items():
        by_tone[tone][tick] += count
    support: Counter = Counter()
    for timeline in by_tone.values():
        ticks = sorted(timeline)
        for index, left in enumerate(ticks):
            for right in ticks[index + 1:]:
                support[right - left] += min(timeline[left], timeline[right])
    return support


def extract(source: Counter, scatter: List[int]) -> Counter:
    """在 ``scatter`` 下按升序贪心提取 kernel（对应 ``BoundedTec::extract_from``）。"""
    work = Counter(source)
    kernel: Counter = Counter()
    for point in sorted(source):
        capacity = work.get(point, 0)
        if capacity <= 0:
            continue
        tick, tone = point
        base = capacity
        for offset in scatter:
            base = min(base, work.get((tick + offset, tone), 0))
        if base <= 0:
            continue
        for offset in scatter:
            work[(tick + offset, tone)] -= base
        kernel[point] += base
    return kernel


def _family(residual: Counter, d: int, max_len: int,
            budget: int) -> Tuple[int, List[Tuple[Counter, int]], Counter]:
    work = Counter(residual)
    layers: List[Tuple[Counter, int]] = []
    total = 0
    for arity in range(max_len, 1, -1):
        if len(layers) >= budget:
            break
        scatter = [i * d for i in range(1, arity)]
        kernel = extract(work, scatter)
        gain = sum(kernel.values()) * len(scatter)
        if gain <= 0:
            continue
        for point, count in kernel.items():
            tick, tone = point
            for offset in [0] + scatter:
                work[(tick + offset, tone)] -= count
        work = Counter({k: v for k, v in work.items() if v > 0})
        layers.append((kernel, len(scatter)))
        total += gain
    return total, layers, work


def decompose(plane: Counter, max_len: int = 6, max_layers: int = 6,
              min_step: int = 4, top: int = 12):
    """贪心 AP 家族流：返回 ``(layers, residual)``。

    每层是 ``dict(scatter, kernel, span, min_gap, feasible)``。
    """
    residual = Counter(plane)
    layers: List[dict] = []
    while len(layers) < max_layers:
        support = Counter({k: v for k, v in autocorrelation(residual).items()
                           if k >= min_step})
        if not support:
            break
        peak = max(support.values())
        threshold = peak // (max_len - 1)
        candidates = [d for d, v in support.most_common(top) if v > threshold]
        best = None
        for d in candidates:
            total, family_layers, work = _family(
                residual, d, max_len, max_layers - len(layers))
            if total <= 0:
                continue
            deepest = max((arity + 1 for _, arity in family_layers), default=0)
            key = (total, deepest, -d)
            if best is None or key > best[0]:
                best = (key, d, family_layers, work)
        if best is None:
            break
        _, d, family_layers, work = best
        for kernel, arity_minus in family_layers:
            ticks = [tick for tick, _ in kernel]
            span = (max(ticks) - min(ticks)) if ticks else 0
            gap = d
            layers.append({
                "d": d,
                "scatter": [i * d for i in range(1, arity_minus + 1)],
                "kernel": kernel,
                "notes": sum(kernel.values()),
                "reuse": sum(kernel.values()) * arity_minus,
                "span": span,
                "min_gap": gap,
                "feasible": span <= gap,
            })
        residual = Counter(work)
    return layers, residual


def summarize(plane: Counter, **kwargs) -> dict:
    layers, residual = decompose(plane, **kwargs)
    total = sum(plane.values())
    covered = sum(layer["notes"] * (len(layer["scatter"]) + 1)
                  for layer in layers)
    reuse = sum(layer["reuse"] for layer in layers)
    return {
        "notes": total,
        "residual": sum(residual.values()),
        "covered": covered,
        "coverage": covered / total if total else 0.0,
        "reuse": reuse,
        "layers": layers,
        "feasible_layers": [layer for layer in layers if layer["feasible"]],
    }
