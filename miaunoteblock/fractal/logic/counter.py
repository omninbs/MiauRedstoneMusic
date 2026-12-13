"""铜灯二进制计数器（不用红石火把）。

机制（附件）：铜灯被比较器**持续充能时锁住**（外部激活无法翻转）；
比较器读到前一位 lit=0 时才熄灭，该位解锁、可被时钟翻转。

二进制进位 =「位 i 在位 i-1 从 1→0 时翻转」：
- 位 i 由「读位 i-1」的比较器充能；
- 位 i-1 lit=1 → 比较器 15 → 位 i 锁住；
- 位 i-1 lit=0 → 比较器 0 → 位 i 解锁，下一次时钟翻转。
"""

from __future__ import annotations

from typing import Dict, List, Tuple

from ..bricks import comparator

Coord = Tuple[int, int, int]


def _bulb(x: int, y: int, z: int, lit: bool) -> str:
    return ("minecraft:waxed_copper_bulb[lit=%s,powered=false]"
            % ("true" if lit else "false"))


def _dust(east="none", west="none", north="none", south="none") -> str:
    return (f"minecraft:redstone_wire[east={east},north={north},"
            f"power=0,south={south},west={west}]")


def build_counter(bits: int, y: int = 0, z0: int = 0
                  ) -> Tuple[Dict[Coord, str], Coord]:
    """k 位铜灯计数器；返回 ``(world, 时钟粉入口)``。

    位 i 在 x=+2i；比较器在位 i 东侧读它，输出东直接充能位 i+1。
    """
    world: Dict[Coord, str] = {}
    for i in range(bits):
        x = 2 * i
        world[(x, y, z0)] = _bulb(x, y, z0, lit=(i == 0))
        world[(x, y - 1, z0)] = "minecraft:smooth_stone"
        if i + 1 < bits:
            # 比较器读位 i（西侧），输出东 = 位 i+1
            world[(x + 1, y, z0)] = comparator("west")
            world[(x + 1, y - 1, z0)] = "minecraft:smooth_stone"
    # 时钟粉：z0-1 行，连所有铜灯（激活它们）
    for i in range(bits):
        x = 2 * i
        world[(x, y, z0 - 1)] = _dust(north="side", east="side", west="side")
    for i in range(bits - 1):
        world[(2 * i + 1, y, z0 - 1)] = _dust(east="side", west="side")
    world[(2 * bits - 1, y, z0 - 1)] = _dust(east="side", west="side")
    # 时钟入口（最右侧）
    world[(2 * bits, y, z0 - 1)] = _dust(west="side")
    for (x, yy, z) in list(world):
        if world[(x, yy, z)].startswith("minecraft:redstone_wire") and (x, yy - 1, z) not in world:
            world[(x, yy - 1, z)] = "minecraft:smooth_stone"
    return world, (2 * bits, y, z0 - 1)
