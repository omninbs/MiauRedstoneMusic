"""铜灯生成模式：复刻参考项目的铜灯控制器 + 抽头延迟线。

- 铜灯 T 触发器产生单脉冲（红石块 → 铜灯 → 比较器 → 侦测器）；
- 单脉冲驱动 TEC 的抽头延迟链，在 scatter 偏移处重放抽象头（kernel）；
- 未覆盖的残余音符用内部 compact 组件铺线。
"""

from __future__ import annotations

from typing import Optional

from .base import GenerationResult


class CopperGenerator:
    name = "copper"
    title = "铜灯抽象头延迟"

    def build(self, song, options: Optional[dict] = None) -> GenerationResult:
        from ..copper_head import build_world

        options = options or {}
        world, launch = build_world(
            song,
            max_len=options.get("max_len", 6),
            max_layers=options.get("max_layers", 6),
            min_step=options.get("min_step", 4),
            per_tick=options.get("per_tick", 3),
        )
        for pos in launch:
            world[tuple(pos)] = "minecraft:redstone_block"
        world = {pos: block for pos, block in world.items() if block is not None}
        return GenerationResult(self.name, world, launch,
                                {"layer": "copper"})
