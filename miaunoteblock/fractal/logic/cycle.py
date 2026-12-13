"""环形片段：一条 N tick 的链首尾相连，循环播放。

这是用户「环状结构」的直线化放大：Loop 模板的两个音符盒换成 N 个音符，
末端绕回起点形成环，用一个脉冲启动后持续循环（用按钮按住来演示）。

单 lane、每 tick 单音；多音/lock 停止留给后续。
"""

from __future__ import annotations

from typing import Dict, List, Tuple

from ..bricks import note_block, repeater

Coord = Tuple[int, int, int]
Tone = Tuple[int, int]


def _dust(east="none", west="none", north="none", south="none") -> str:
    return (f"minecraft:redstone_wire[east={east},north={north},"
            f"power=0,south={south},west={west}]")


def build_cycle(tones: List[Tone], y: int = 0, z0: int = 0
                ) -> Tuple[Dict[Coord, str], Coord]:
    """生成 N tick 的环形链；返回 ``(world, 按钮)``。

    几何：

        按钮(2) ─ 粉(1) ─ repeater(0) → 音符(-1) → repeater(-2) → …
                                ↑                                    │
                                └──────── 绕回粉(z=1) ───────────────┘
    """
    if len(tones) < 2:
        raise ValueError("至少 2 个音符才能成环")
    n = len(tones)
    world: Dict[Coord, str] = {}
    for index, tone in enumerate(tones):
        world[(-2 * index, y, z0)] = repeater(1, "west")
        world[(-2 * index - 1, y, z0)] = note_block(
            (tone[0], tone[1], 100, 100), None)
        world[(-2 * index, y - 1, z0)] = "minecraft:smooth_stone"
    # 起点输入格放粉（绕回 + 启动脉冲都注入这里）；用 launch 红石块在 (2) 启动
    world[(1, y, z0)] = _dust(south="side")
    # 绕回：末端音符盒 (-2n+1) 侧面引粉，沿 z=1 回到起点粉
    last_x = -2 * n + 1
    world[(last_x, y, z0 + 1)] = _dust(north="side", east="side")
    for x in range(last_x + 1, 1):
        world[(x, y, z0 + 1)] = _dust(east="side", west="side")
    world[(1, y, z0 + 1)] = _dust(east="side", north="side")
    world[(1, y, z0)] = _dust(east="side", south="side")
    # 粉支撑
    for (x, y2, z) in list(world):
        block = world[(x, y2, z)]
        if block.startswith("minecraft:redstone_wire") and (x, y2 - 1, z) not in world:
            world[(x, y2 - 1, z)] = "minecraft:smooth_stone"
    return world, (2, y, z0)
