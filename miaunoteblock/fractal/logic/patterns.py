"""LR 模板库：把「一个 tick 一列音符」编译成可运行的铜灯分支结构。

所有几何都从 ``docs/schem/LR*.schem`` 的 Paper 实测结构反推，约定：

* 信号沿 **−X** 传播（按钮在最东侧，和 ``LR2.schem`` 一致）；
* 1 个歌曲 tick = 2 格 X（1 中继器 + 1 音符列）；
* 一个音符列最多 3 个音符，沿 Z 并排（中心音符被中继器强充能，
  两侧音符被「被充能的方块」激活，Paper 已在 ``LR6.schem`` 验证）；
* 铜灯紧贴最后一个前缀列，被该列音符盒激活而翻转；比较器在铜灯西侧
  读 15/0，输出进入分支尾链；分支尾为空时直接不生成（LR2 的「空分支」）。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional, Sequence, Tuple

from ..bricks import (chain_block, comparator, instrument_block, note_block,
                      repeater)

Coord = Tuple[int, int, int]
Tone = Tuple[int, int]  # (instrument, key)

# 底座/支撑方块：不改变 harp 音色，且是导体（可承载红石粉与中继器）。
SUPPORT = chain_block()


def _put(world: Dict[Coord, str], pos: Coord, block: Optional[str]) -> None:
    if block is not None:
        world[pos] = block


def note_column(x: int, y: int, z0: int, tones: Sequence[Tone]) -> Dict[Coord, str]:
    """一个 tick 的音符列：1–3 个并排音符，中心被链强充能。

    ``tones`` 超过 3 个时只取前 3 个（更密的音应由上游拆到多条 lane）。
    """
    tones = list(tones)[:3]
    world: Dict[Coord, str] = {}
    if not tones:
        # 空 tick：时间轴中继器照常走，只是这一列没有音符盒。
        return world
    offsets = {1: (0,), 2: (0, 1), 3: (-1, 0, 1)}[len(tones)]
    for offset, tone in zip(offsets, tones):
        z = z0 + offset
        _put(world, (x, y, z),
             note_block((tone[0], tone[1], 100, 100), None))
        # harp（0 号）由“下方不是乐器方块”决定，悬空即可 → 省一块底座；
        # 其他乐器必须有底座。
        _put(world, (x, y - 1, z),
             instrument_block((tone[0], tone[1], 100, 100), None))
    return world


def _repeater(x: int, y: int, z: int) -> Dict[Coord, str]:
    """沿 −X 输出的中继器（``toward`` 是输出方向）。"""
    return {(x, y, z): repeater(1, "west"),
            (x, y - 1, z): SUPPORT}


def _supports(world: Dict[Coord, str]) -> None:
    """给粉/中继器/比较器/铜灯/按钮补支撑（下方为空才补）。"""
    need = {block.split("[", 1)[0] for block in world.values()}
    components = {
        "minecraft:redstone_wire", "minecraft:repeater",
        "minecraft:comparator", "minecraft:stone_button",
        "minecraft:lever", "minecraft:redstone_torch",
        "minecraft:redstone_wall_torch", "minecraft:observer",
    }
    if not (need & components):
        return
    for (x, y, z), block in list(world.items()):
        if block.split("[", 1)[0] not in components:
            continue
        below = (x, y - 1, z)
        if below in world:
            continue
        world[below] = SUPPORT


@dataclass
class BranchResult:
    """一次分支生成的结果。"""

    world: Dict[Coord, str]
    launch: List[Coord]          # 按钮位置（供 Paper --button）
    lamp: Coord                  # 铜灯
    comparator: Coord
    tail_start: Optional[Coord]  # 分支第一列；空分支为 None
    prefix_ticks: int
    tail_ticks: int

    def report(self) -> dict:
        return {
            "prefix_ticks": self.prefix_ticks,
            "tail_ticks": self.tail_ticks,
            "lamp": self.lamp,
            "comparator": self.comparator,
            "tail_start": self.tail_start,
            "blocks": len(self.world),
            "note_blocks": sum(
                1 for block in self.world.values()
                if block.startswith("minecraft:note_block")),
        }


def build_branch(prefix: Sequence[Sequence[Tone]],
                 tail: Optional[Sequence[Sequence[Tone]]] = None,
                 y: int = 0, z0: int = 0) -> BranchResult:
    """生成「共享前缀 + 铜灯分支 + 可选空分支」的结构。

    ``prefix`` 与 ``tail`` 都是「每个歌曲 tick 一列音符」的列表。
    ``tail is None`` 表示空分支（LR2 的最小形式）。
    """
    if not prefix:
        raise ValueError("prefix 不能为空")
    world: Dict[Coord, str] = {}

    # 按钮 → 第一个中继器 → 第一列音符 → …（中继器在 x=-2i，列在 -2i-1）。
    for index, tones in enumerate(prefix):
        world.update(_repeater(-2 * index, y, z0))
        world.update(note_column(-2 * index - 1, y, z0, tones))

    last_x = -2 * (len(prefix) - 1) - 1
    lamp = (last_x - 1, y, z0)
    world[lamp] = "minecraft:waxed_copper_bulb[lit=false,powered=false]"
    world[(lamp[0], y - 1, lamp[2])] = SUPPORT

    comp = (lamp[0] - 1, y, z0)
    world[comp] = comparator("east")  # 输入东侧（铜灯），输出西
    world[(comp[0], y - 1, comp[2])] = SUPPORT

    tail_start = None
    tail_len = 0
    if tail:
        for index, tones in enumerate(tail):
            x = comp[0] - 1 - 2 * index
            world.update(note_column(x, y, z0, tones))
            if index + 1 < len(tail):
                world.update(_repeater(x - 1, y, z0))
            if index == 0:
                tail_start = (x, y, z0)
        tail_len = len(tail)

    button = (1, y, z0)
    world[button] = "minecraft:stone_button[face=floor,facing=west,powered=false]"
    world[(1, y - 1, z0)] = SUPPORT
    _supports(world)
    return BranchResult(world, [button], lamp, comp, tail_start,
                        len(prefix), tail_len)


# ── 伪延音 Loop ────────────────────────────────────────────────

class LoopKind(str, Enum):
    """``docs/schem`` 提供的两个伪延音版本（时长按奇/偶 gt 区分）。"""

    ODD_11 = "11gt"
    EVEN_14 = "14gt"


# 从 docs/schem/LR-Loop-*.schem 归一化后的模板（坐标已减去最小角）。
_LOOP_TEMPLATES: Dict[LoopKind, Dict[Coord, str]] = {
    LoopKind.ODD_11: {
        (0, 0, 1): "minecraft:redstone_wire[east=side,north=none,power=0,south=side,west=none]",
        (0, 0, 2): "minecraft:repeater[delay=4,facing=south,locked=false,powered=false]",
        (0, 0, 3): "minecraft:repeater[delay=4,facing=south,locked=false,powered=false]",
        (0, 0, 4): "minecraft:redstone_wire[east=side,north=side,power=0,south=none,west=none]",
        (1, 0, 1): "minecraft:repeater[delay=4,facing=west,locked=false,powered=false]",
        (1, 0, 4): "minecraft:redstone_wire[east=side,north=none,power=0,south=none,west=side]",
        (2, 0, 0): "minecraft:note_block[instrument=harp,note=0,powered=false]",
        (2, 0, 1): "minecraft:repeater[delay=1,facing=south,locked=false,powered=false]",
        (2, 0, 2): "minecraft:redstone_wire[east=none,north=side,power=0,south=side,west=none]",
        (2, 0, 3): "minecraft:repeater[delay=1,facing=south,locked=false,powered=false]",
        (2, 0, 4): "minecraft:redstone_wire[east=none,north=side,power=0,south=side,west=side]",
        (2, 0, 5): "minecraft:observer[facing=south,powered=false]",
        (3, 0, 0): "minecraft:redstone_wire[east=none,north=side,power=0,south=side,west=none]",
        (3, 0, 1): "minecraft:repeater[delay=1,facing=north,locked=false,powered=false]",
        (3, 0, 2): "minecraft:note_block[instrument=harp,note=0,powered=false]",
    },
    LoopKind.EVEN_14: {
        (0, 0, 7): "minecraft:light_gray_wool",
        (1, 0, 1): "minecraft:note_block[instrument=harp,note=0,powered=false]",
        (1, 0, 2): "minecraft:repeater[delay=1,facing=south,locked=false,powered=false]",
        (1, 0, 3): "minecraft:redstone_wire[east=none,north=side,power=0,south=side,west=none]",
        (1, 0, 4): "minecraft:repeater[delay=1,facing=south,locked=false,powered=false]",
        (1, 0, 5): "minecraft:redstone_wire[east=side,north=side,power=0,south=side,west=none]",
        (1, 0, 6): "minecraft:observer[facing=south,powered=false]",
        (2, 0, 1): "minecraft:redstone_wire[east=none,north=side,power=0,south=side,west=none]",
        (2, 0, 2): "minecraft:repeater[delay=1,facing=north,locked=false,powered=false]",
        (2, 0, 3): "minecraft:note_block[instrument=harp,note=0,powered=false]",
        (2, 0, 5): "minecraft:redstone_wire[east=side,north=none,power=0,south=none,west=side]",
        (3, 0, 2): "minecraft:repeater[delay=4,facing=east,locked=false,powered=false]",
        (3, 0, 5): "minecraft:repeater[delay=3,facing=west,locked=false,powered=false]",
        (4, 0, 2): "minecraft:redstone_wire[east=none,north=none,power=0,south=side,west=side]",
        (4, 0, 3): "minecraft:repeater[delay=4,facing=south,locked=false,powered=false]",
        (4, 0, 4): "minecraft:repeater[delay=4,facing=south,locked=false,powered=false]",
        (4, 0, 5): "minecraft:redstone_wire[east=none,north=side,power=0,south=none,west=side]",
        (6, 0, 0): "minecraft:light_gray_wool",
    },
}

# 模板里已有的支撑：粉/中继器/按钮需要下方方块，原结构建在已有地面上。
_LOOP_INPUT: Dict[LoopKind, Coord] = {
    LoopKind.ODD_11: (0, 0, 1),
    LoopKind.EVEN_14: (1, 0, 5),
}


def build_loop(origin: Coord = (0, 0, 0), kind: LoopKind = LoopKind.ODD_11
               ) -> Tuple[Dict[Coord, str], Coord]:
    """复制一个伪延音 Loop；返回 ``(world, 输入粉的位置)``。

    模板的观察者/羊毛是原结构的标记，保留原样；调用方负责把输入粉
    接到上一段的输出上（同一 tick 内只能有一个 Loop 被触发）。
    """
    kind = LoopKind(kind)
    ox, oy, oz = origin
    world: Dict[Coord, str] = {}
    for (x, y, z), block in _LOOP_TEMPLATES[kind].items():
        world[(x + ox, y + oy, z + oz)] = block
    _supports(world)
    ix, iy, iz = _LOOP_INPUT[kind]
    return world, (ix + ox, iy + oy, iz + oz)


def _dust(east="none", west="none", north="none", south="none") -> str:
    return (f"minecraft:redstone_wire[east={east},north={north},"
            f"power=0,south={south},west={west}]")


def build_choice(prefix: Sequence[Sequence[Tone]], tone_a: Tone,
                 tone_b: Optional[Tone] = None, lamp_lit: bool = False,
                 y: int = 0, z0: int = 0) -> BranchResult:
    """直线化的「二选一」：铜灯状态决定本轮播 A 还是 B。

    物理：

        前缀链 ── 最后音符盒 ──（旁边）铜灯
                          │            │
                          └─ P 粉 ── 比较器（作差）── 音符 A
                                       ▲
                                    铜灯比较器 C（15/0）

    * ``P`` 是前缀最后一个音符盒的强充能，经过粉进入门控比较器的主输入；
    * 门控比较器用**作差**模式，侧输入 = 铜灯状态（中继器补到 15 强度）；
    * 铜灯 lit=false → 侧输入 0 → A 响；lit=true → 侧输入 15 → A 静音。
    * ``tone_b`` 目前只用于报告（B 分支留给后续的对称门控）。
    """
    if not prefix:
        raise ValueError("prefix 不能为空")
    world: Dict[Coord, str] = {}
    for index, tones in enumerate(prefix):
        world.update(_repeater(-2 * index, y, z0))
        world.update(note_column(-2 * index - 1, y, z0, tones))
    last_x = -2 * (len(prefix) - 1) - 1
    # 铜灯贴在最后音符列的侧面
    lamp = (last_x, y, z0 + 1)
    world[lamp] = ("minecraft:waxed_copper_bulb[lit=%s,powered=false]"
                   % ("true" if lamp_lit else "false"))
    world[(lamp[0], y - 1, lamp[2])] = SUPPORT
    # C：读铜灯，输出南
    comp_c = (last_x, y, z0 + 2)
    world[comp_c] = comparator("north")
    # P：最后音符盒东侧直接挂一根粉，进入门控的主输入（东侧背面）
    world[(last_x - 1, y, z0)] = _dust(east="side", west="side")
    # 门控比较器：主输入东（P），输出西 → 音符 A
    gate = (last_x - 2, y, z0)
    world[gate] = comparator("east", mode="subtract")
    world[(gate[0], y - 1, gate[2])] = SUPPORT
    world[(gate[0] - 1, y, z0)] = note_block(
        (tone_a[0], tone_a[1], 100, 100), None)
    # C（读铜灯）输出南 → 粉引到中继器 → 门控侧输入（南侧一格）
    world[(last_x, y, z0 + 3)] = _dust(north="side", west="side")
    world[(last_x - 1, y, z0 + 3)] = _dust(east="side", west="side")
    world[(last_x - 2, y, z0 + 3)] = _dust(east="side", south="side")
    # 中继器放在侧输入格 (z0+1)，指向比较器（输出北 = z0）
    world[(last_x - 2, y, z0 + 1)] = (
        "minecraft:repeater[delay=1,facing=south,locked=false,powered=false]")
    world[(last_x - 2, y, z0 + 2)] = _dust(north="side", south="side")
    button = (1, y, z0)
    world[button] = "minecraft:stone_button[face=floor,facing=west,powered=false]"
    world[(1, y - 1, z0)] = SUPPORT
    _supports(world)
    return BranchResult(world, [button], lamp, comp_c, None,
                        len(prefix), 1)
