"""把分析结果铺成可运行的方块世界。

当前实现是可验证的垂直切片：**单分歧点**（共享前缀 + 最多两个尾部变体）。
两个变体里只有一个用铜灯直通分支生成，另一个按「空分支」处理（不生成），
因此它对应 ``LR2`` 的语义：共享前缀每次都响，分支只在铜灯点亮的那一轮响。

双非空分支（火把反相/比较器作差）在 ``docs/logic-plan.md`` 的 M4；
在它落地前，这里会在报告里明确标注「第二个变体被丢弃」，不会静默少音。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from ..nbs import Song
from .analyze import SplitPlan, analyze_song
from .patterns import BranchResult, build_branch

Coord = Tuple[int, int, int]


@dataclass
class GeneratedPlan:
    world: Dict[Coord, str]
    launch: List[Coord]
    result: BranchResult
    plan: SplitPlan
    dropped_variants: int

    def report(self) -> dict:
        data = self.result.report()
        data.update({
            "dropped_variants": self.dropped_variants,
            "saved_note_blocks": self.plan.saved_note_blocks,
            "variants": len(self.plan.variants),
            "feasible": self.plan.feasible,
        })
        return data


def build_from_plan(plan: SplitPlan) -> GeneratedPlan:
    """按单分歧点方案生成世界（只铺第一个变体的尾部）。"""
    tail = plan.variants[0].seq if plan.variants else None
    result = build_branch(plan.shared_prefix, tail)
    return GeneratedPlan(result.world, result.launch, result, plan,
                         dropped_variants=max(0, len(plan.variants) - 1))


def build_song(song: Song) -> Tuple[Optional[GeneratedPlan], dict]:
    """分析 + 生成；不可行时返回 ``(None, 报告)``。"""
    analysis = analyze_song(song)
    if "error" in analysis:
        return None, analysis
    plan: SplitPlan = analysis["plan"]
    if not plan.feasible:
        return None, analysis
    return build_from_plan(plan), analysis
