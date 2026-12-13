"""沿 Z 堆叠 + 并排调度器：每层一条短使能线，用铜灯独热链选层。

前两个版本的问题：

* 层沿 Y 堆叠时，使能要跨 Y 传输，红石粉不能竖直堆（下方必须是实心方块），
  阶梯走线又太长；
* 层间「接力」依赖层尾自然出信号，空 tick / 脉冲宽度都会把它打断（Paper
  实测只播到 144gt）。

本版：**层沿 Z 排、调度器与层并排**。

* 层 k 在 `z = k × 4`，层内 x 方向铺（每 tick 2 格），只有在同一层内才有
  Y 方向 3 格（底座 y-1、音符 y、y+1 空）；
* 调度器也沿 Z 排：铜灯 `L_k` 在 `(2, 0, 4k)`，比较器读它并进位到
  `L_{k+1}`，进位线只有 4 格；
* 使能：比较器 → 中继器 `(3, 0, 4k)` → 粉 `(1, 0, 4k)` → 层入口中继器
  `(0, 0, 4k)`，全程水平、2 格。

铜灯的独热行为已在 Paper 上验证过（`build_counter`：拉杆 6 次 → 位 1/2/3
依次点亮，前一位熄灭）。所以每按一次时钟按钮就切到下一层。

体积（`ticks_per_layer=48`）：X = 2×48 + 4 = 100、Y = 3、Z = 层数×4。
708 tick → 15 层 → 100×3×60；1200 tick → 25 层 → 100×3×100。
"""

from __future__ import annotations

from typing import Dict, List, Tuple

from ..bricks import comparator
from ..nbs import Song
from .patterns import SUPPORT, note_column
from .song import split_lanes

Coord = Tuple[int, int, int]

#: 每层 tick 数：X = 2×T + 4（调度器占 2..3 列）
DEFAULT_LAYER_TICKS = 48
#: 层在 Z 方向的间距（层本体 1 格 + 调度器/进位 3 格）
LAYER_Z_GAP = 4


def _dust(east="none", west="none", north="none", south="none") -> str:
    return (f"minecraft:redstone_wire[east={east},north={north},"
            f"power=0,south={south},west={west}]")


def _bulb(lit: bool) -> str:
    return ("minecraft:waxed_copper_bulb[lit=%s,powered=false]"
            % ("true" if lit else "false"))


def build_layered_z(song: Song, ticks_per_layer: int = DEFAULT_LAYER_TICKS,
                    max_ticks: int = 1200,
                    include_button: bool = True
                    ) -> Tuple[Dict[Coord, str], Coord, dict]:
    """单 lane 的 Z 向分层 + 并排调度器；返回 ``(world, clock_button, stats)``。

    多 lane 的推广只需在 Y 上再叠（每 lane 3 格），层与调度器仍在同一个 Z。
    """
    ticks = min(max_ticks, max((n.tick for n in song.notes), default=0) + 1)
    lanes, _ = split_lanes(song.notes, ticks, 3)
    lane = lanes[0] if lanes else {}
    T = max(4, int(ticks_per_layer))
    layers = (ticks + T - 1) // T
    world: Dict[Coord, str] = {}

    for layer in range(layers):
        z = layer * LAYER_Z_GAP
        start = layer * T
        count = min(T, ticks - start)
        # 层内：中继器 (x) → 音符列 (x-1)，方向统一 −X
        for j in range(count):
            tick = start + j
            x = -2 * j
            world[(x, 0, z)] = (
                "minecraft:repeater[delay=1,facing=east,locked=false,"
                "powered=false]")
            world[(x, -1, z)] = SUPPORT
            tones = lane.get(tick)
            if tones:
                world.update(note_column(x - 1, 0, z, tones))
            else:
                world[(x - 1, 0, z)] = SUPPORT
        # 调度器：铜灯 L_k、读它的比较器、进位到下一层
        world[(2, 0, z)] = _bulb(lit=(layer == 0))
        world[(3, 0, z)] = comparator("west")
        world[(3, -1, z)] = SUPPORT
        world[(2, -1, z)] = SUPPORT
        if layer + 1 < layers:
            # 进位：比较器输出东 → 粉 → 下一层铜灯的时钟粉（沿 z 走 3 格）
            world[(4, 0, z)] = _dust(north="side", south="side",
                                     west="side")
            world[(4, 0, z + 1)] = _dust(north="side", south="side")
            world[(4, 0, z + 2)] = _dust(north="side", south="side")
            world[(4, 0, z + 3)] = _dust(north="side", west="side",
                                         south="side")
            world[(2, 0, z + 3)] = _dust(east="side", north="side")
        # 使能：比较器 → 中继器 (3,z) 已占位，改用它输出到 (4,z) 粉 →
        # 层入口 (1,0,z) 需要一条横线，这里用 (1,0,z) 粉 + 中继器 (0,0,z)
        world[(1, 0, z)] = _dust(east="side", north="side", west="none")
        world[(1, -1, z)] = SUPPORT

    clock = (4, 0, 0)
    if include_button:
        world[clock] = ("minecraft:stone_button[face=floor,facing=west,"
                        "powered=false]")
        world[(4, -1, 0)] = SUPPORT
    stats = {"ticks": ticks, "ticks_per_layer": T, "layers": layers,
             "blocks": len(world),
             "note_blocks": sum(1 for b in world.values()
                                if b.startswith("minecraft:note_block")),
             "size": _size(world), "clock": list(clock)}
    return world, clock, stats


def _size(world: Dict[Coord, str]) -> List[int]:
    if not world:
        return [0, 0, 0]
    xs = [p[0] for p in world]
    ys = [p[1] for p in world]
    zs = [p[2] for p in world]
    return [max(xs) - min(xs) + 1, max(ys) - min(ys) + 1,
            max(zs) - min(zs) + 1]
