"""伪延音 Loop：一次触发 → 固定时长的 2 gt 间隔重复。

结构与参数来自 ``docs/schem/LR-Loop-11gt/14gt.schem`` 的 Paper 实测：

* 触发端必须是一个**侦测器**（长充能会让电路变成常亮死亡电路）；
* 侦测器脉冲启动主环（两个音符盒交替，主环 4 gt 一圈）；
* 同时脉冲沿 lock 链前进，链尾锁定主环里的一个中继器 → 停止；
* ``11gt`` 版锁右边中继器，覆盖**偶数**长度；``14gt`` 版锁左边中继器，
  覆盖**奇数**长度（两版相差 2 gt 相位）。

11gt 版的实测表（两个 lock 中继器的 delay → 输出）：

| a\b | 1 | 2 | 3 | 4 |
| :-- | :-- | :-- | :-- | :-- |
| 1 | 4/6 | 6/10 | 6/10 | 8/14 |
| 2 | 6/10 | 6/10 | 8/14 | 8/14 |
| 3 | 6/10 | 8/14 | 8/14 | 10/18 |
| 4 | 8/14 | 8/14 | 10/18 | 10/18 |

（单元格 = 输出音符数 / 首尾跨度 gt）

拟合公式：``span = 4 * ceil((a+b)/2) + 2``，``notes = span/2 + 1``。
因此 11gt 版能精确覆盖任意**偶数**长度 ``L = 2k+2``（k≥1），
即 L ∈ {4, 6, 8, 10, ...}；L < 4 的延音不值得上 Loop。
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

Coord = Tuple[int, int, int]


@dataclass(frozen=True)
class LoopPlan:
    """一个 Loop 的配置。"""

    version: str          # "11gt" / "14gt"
    delay_a: int
    delay_b: int
    notes: int            # 输出音符数（= 延音 tick 数）
    span_gt: int          # 首尾音符的 gt 跨度

    @property
    def length_ticks(self) -> int:
        return self.notes


# Paper 实测：目标延音 tick 数 → (delay_a, delay_b)。
# 11gt 覆盖偶数长度，14gt 覆盖奇数长度；表外长度不做 Loop（回退线性）。
_TABLE: Dict[str, Dict[int, Tuple[int, int]]] = {
    "11gt": {4: (1, 1), 6: (2, 2), 8: (4, 2), 10: (4, 4)},
    "14gt": {7: (1, 1), 9: (1, 2), 11: (1, 4), 13: (4, 4)},
}


def _delays_for(notes: int, version: str) -> Optional[Tuple[int, int]]:
    return _TABLE[version].get(notes)


def loop_for_length(notes: int) -> Optional[LoopPlan]:
    """给延音长度（tick 数）选一个能精确覆盖的 Loop；不能精确则 ``None``。"""
    version = "11gt" if notes % 2 == 0 else "14gt"
    delays = _delays_for(notes, version)
    if delays is None:
        return None
    a, b = delays
    return LoopPlan(version, a, b, notes, 2 * (notes - 1))


def supports(notes: int) -> bool:
    return loop_for_length(notes) is not None


# 触发到第一个音的内部延迟（gt），需要按实测标定；当前先记 0，
# build.py 会在生成后用 Paper 校时并写入补偿。
TRIGGER_OFFSET_GT = 0


def loop_blocks(plan: LoopPlan) -> Tuple[Dict[Coord, str], Coord]:
    """生成 Loop 世界；返回 ``(world, 侦测器触发面坐标)``。

    触发面是侦测器面对的格子：在那一格放置/移除方块会产生一次脉冲。
    坐标按 ``patterns`` 的模板方向（observer 朝 +Z）。
    """
    from .patterns import LoopKind, build_loop

    kind = LoopKind.ODD_11 if plan.version == "11gt" else LoopKind.EVEN_14
    world, _input = build_loop((0, 0, 0), kind)
    # LR 奇/偶数时长：驱动粉向西拐，不指向东侧回授音符盒。
    # 保留原版输入中继器及已校准的锁停时间。
    x, z = (2, 2) if plan.version == '11gt' else (1, 3)
    world[x, 0, z] = _dust(north='side', south='side', west='side')
    world[x-1, 0, z] = _dust(east='side', west='side')
    world[x-1, -1, z] = 'minecraft:smooth_stone'
    # 覆盖两个 lock 中继器的 delay。
    if plan.version == "11gt":
        # build_loop 返回的是归一化坐标（origin=(0,0,0)），不是 schem 原始坐标
        coords = [(0, 0, 2), (0, 0, 3)]
    else:
        coords = [(4, 0, 3), (4, 0, 4)]
    for (x, y, z), delay in zip(coords, (plan.delay_a, plan.delay_b)):
        world[(x, y, z)] = (
            f"minecraft:repeater[delay={delay},facing=south,"
            f"locked=false,powered=false]")
    # 侦测器面对的那一格（模板里 observer 朝 +Z）。
    trigger = (2, 0, 6) if plan.version == "11gt" else (1, 0, 7)
    return world, trigger


def build_loop_with_trigger(plan: LoopPlan) -> Tuple[Dict[Coord, str], Coord]:
    """Loop + 已验证的触发链；返回 ``(world, 按钮坐标)``。

    触发链（Paper 实测 10 音，与 (4,4) 表一致）：

        按钮 → r1e → 强充能方块 X → r1s(触发指示器) → 侦测器 → Loop

    侦测器检测的是触发指示器的 ``powered`` 变化，所以必须用中继器/
    音符盒这类会改变 blockstate 的方块，不能用“通电的方块”。
    """
    world, trigger = loop_blocks(plan)
    tx, ty, tz = trigger
    world[(tx, ty, tz)] = (
        "minecraft:repeater[delay=1,facing=south,locked=false,powered=false]")
    world[(tx, ty, tz + 1)] = "minecraft:smooth_stone"
    world[(tx + 1, ty, tz + 1)] = (
        "minecraft:repeater[delay=1,facing=east,locked=false,powered=false]")
    world[(tx + 2, ty, tz + 1)] = (
        "minecraft:stone_button[face=floor,facing=west,powered=false]")
    for (x, y, z) in list(world):
        if (x, y - 1, z) not in world:
            world[(x, y - 1, z)] = "minecraft:smooth_stone"
    return world, (tx + 2, ty, tz + 1)


def _dust(east="none", west="none", north="none", south="none",
          power: int = 0) -> str:
    return (f"minecraft:redstone_wire[east={east},north={north},"
            f"power={power},south={south},west={west}]")


def build_loop_plus1(plan: LoopPlan) -> Dict[Coord, str]:
    """把 lock 链入口的 dust (1,4) 换成 r4，Loop 增加 8gt（Paper 已验证）。

    这是当前模板唯一有空间的加长位；``notes = plan.notes + 4``。
    """
    world, _ = loop_blocks(plan)
    world[(1, 0, 4)] = (
        "minecraft:repeater[delay=4,facing=east,locked=false,powered=false]")
    return world


def build_loop_extended(plan: LoopPlan, k: int) -> Dict[Coord, str]:
    """在 lock 链前插入 ``k`` 对 r4（去程 z=2 / 回程 z=0，隔一格防粉互连）。

    (0,2) 的 r4s 换成 dust，信号沿 x 负方向去程，末端转弯到 z=0 回程，
    回到 (0,1) 的 r4w 输入。每对 r4 增加 8 + 8 = 16 gt。
    """
    if k < 1:
        return loop_blocks(plan)[0]
    world, _ = loop_blocks(plan)
    # (0,2) 改成 dust：接 (0,3) 的输出，并往西引
    world[(0, 0, 2)] = _dust(east="side", south="side")
    world[(0, 0, 1)] = _dust(south="side")
    # 去程 z=2，每 2 格一个 r4(east)
    world[(-1, 0, 2)] = _dust(east="side", west="side")
    for i in range(k):
        rx = -2 - 2 * i
        world[(rx, 0, 2)] = (
            "minecraft:repeater[delay=4,facing=east,locked=false,powered=false]")
        world[(rx - 1, 0, 2)] = _dust(east="side", west="side")
    # 转弯：粉不能跨 z=1 直接连 z=0，用一个 r4s 从中继 z=2 → z=0
    turn_x = -2 - 2 * (k - 1) - 1
    world[(turn_x, 0, 2)] = _dust(east="side", west="side")
    world[(turn_x, 0, 1)] = (
        "minecraft:repeater[delay=4,facing=south,locked=false,powered=false]")
    world[(turn_x, 0, 0)] = _dust(south="side", east="side")
    # 回程 z=0，每 2 格一个 r4(west)
    for i in range(k):
        rx = turn_x + 1 + 2 * i
        world[(rx, 0, 0)] = (
            "minecraft:repeater[delay=4,facing=west,locked=false,powered=false]")
        if i + 1 < k:
            world[(rx + 1, 0, 0)] = _dust(east="side", west="side")
    end_x = turn_x + 1 + 2 * (k - 1)
    world[(end_x + 1, 0, 0)] = _dust(east="side", west="side")
    # 回到 (0,1) 的 r4w 输入
    world[(0, 0, 0)] = _dust(west="side", north="side")
    # (0,1) 只连回程末端 (0,0)，不能连 (0,2)（那是去程起点，会短路）
    world[(0, 0, 1)] = _dust(south="side")
    for (x, y, z) in list(world):
        if (x, y - 1, z) not in world:
            world[(x, y - 1, z)] = "minecraft:smooth_stone"
    return world


def build_loop_with_trigger(plan: LoopPlan) -> Tuple[Dict[Coord, str], Coord]:
    """Loop + 已验证的触发链；返回 ``(world, 按钮坐标)``。

    触发链（Paper 实测 10 音，与 (4,4) 表一致）：

        按钮 → r1e → 强充能方块 X → r1s(触发指示器) → 侦测器 → Loop

    侦测器检测的是触发指示器的 ``powered`` 变化，所以必须用中继器/
    音符盒这类会改变 blockstate 的方块，不能用“通电的方块”。
    """
    world, trigger = loop_blocks(plan)
    tx, ty, tz = trigger
    world[(tx, ty, tz)] = (
        "minecraft:repeater[delay=1,facing=south,locked=false,powered=false]")
    world[(tx, ty, tz + 1)] = "minecraft:smooth_stone"
    world[(tx + 1, ty, tz + 1)] = (
        "minecraft:repeater[delay=1,facing=east,locked=false,powered=false]")
    world[(tx + 2, ty, tz + 1)] = (
        "minecraft:stone_button[face=floor,facing=west,powered=false]")
    for (x, y, z) in list(world):
        if (x, y - 1, z) not in world:
            world[(x, y - 1, z)] = "minecraft:smooth_stone"
    return world, (tx + 2, ty, tz + 1)


def _dust(east="none", west="none", north="none", south="none",
          power: int = 0) -> str:
    return (f"minecraft:redstone_wire[east={east},north={north},"
            f"power={power},south={south},west={west}]")


def build_loop_plus1(plan: LoopPlan) -> Dict[Coord, str]:
    """把 lock 链入口的 dust (1,4) 换成 r4，Loop 增加 8gt（Paper 已验证）。

    这是当前模板唯一有空间的加长位；``notes = plan.notes + 4``。
    """
    world, _ = loop_blocks(plan)
    world[(1, 0, 4)] = (
        "minecraft:repeater[delay=4,facing=east,locked=false,powered=false]")
    return world


def build_loop_extended(plan: LoopPlan, k: int) -> Dict[Coord, str]:
    """在 lock 链前插入 ``k`` 对 r4（去程 z=5 + 回程 z=4），延长 Loop。

    (1,4) 断开原来的直连，信号绕到 z=5 向西、转弯、z=4 向东回到 (0,4)。
    每对 r4 增加 8 + 8 = 16 gt；旋转 180° 后这两行落在 z=5/6，不会与
    触发链（z=3/4）重叠。
    """
    if k < 1:
        return loop_blocks(plan)[0]
    world, _ = loop_blocks(plan)
    # (1,4) 引到 z=5；断开 (1,4)-(0,4)
    world[(1, 0, 4)] = _dust(east="side", north="side")
    world[(0, 0, 4)] = _dust(east="side", north="side")
    # 去程 z=5
    world[(1, 0, 5)] = _dust(north="side", west="side")
    world[(0, 0, 5)] = _dust(east="side", west="side")
    world[(-1, 0, 5)] = _dust(east="side", west="side")
    for i in range(k):
        rx = -2 - 2 * i
        world[(rx, 0, 5)] = (
            "minecraft:repeater[delay=4,facing=east,locked=false,powered=false]")
        world[(rx - 1, 0, 5)] = _dust(east="side", west="side")
    # 转弯：去程末端 → z=4
    turn_x = -2 - 2 * (k - 1) - 1
    world[(turn_x, 0, 5)] = _dust(east="side", south="side")
    world[(turn_x, 0, 4)] = _dust(north="side", east="side")
    # 回程 z=4
    for i in range(k):
        rx = turn_x + 1 + 2 * i
        world[(rx, 0, 4)] = (
            "minecraft:repeater[delay=4,facing=west,locked=false,powered=false]")
        if i + 1 < k:
            world[(rx + 1, 0, 4)] = _dust(east="side", west="side")
    end_x = turn_x + 1 + 2 * (k - 1)
    world[(end_x + 1, 0, 4)] = _dust(east="side", west="side")
    # 回接到 (0,4) → r4s(0,3)
    world[(0, 0, 4)] = _dust(east="side", north="side")
    for (x, y, z) in list(world):
        if (x, y - 1, z) not in world:
            world[(x, y - 1, z)] = "minecraft:smooth_stone"
    return world


def build_loop_single_pulse(plan: LoopPlan) -> Tuple[Dict[Coord, str], Coord]:
    """Loop + 铜灯单脉冲触发（与 ``sustain`` 的触发链一致，已验证）。

    返回 ``(world, 按钮坐标)``。触发链：

        按钮 → r1e → 音符盒 → r1s → 方块 → 铜灯 → 比较器 → 侦测器 → Loop
    """
    from .geometry import rotate_point, rotate_world, translate

    world, trigger = loop_blocks(plan)
    world = rotate_world(world, 2)
    rotated = rotate_point(trigger, 2)
    world = translate(world, -rotated[0], 0, 4 - rotated[2])
    world[(0, 0, 0)] = "minecraft:note_block[instrument=harp,note=5,powered=false]"
    world[(0, 0, 1)] = (
        "minecraft:repeater[delay=1,facing=north,locked=false,powered=false]")
    world[(0, 0, 2)] = "minecraft:smooth_stone"
    world[(0, 0, 3)] = "minecraft:waxed_copper_bulb[lit=false,powered=false]"
    world[(0, 0, 4)] = (
        "minecraft:comparator[facing=north,mode=compare,powered=false]")
    world[(1, 0, 0)] = (
        "minecraft:repeater[delay=1,facing=east,locked=false,powered=false]")
    world[(2, 0, 0)] = (
        "minecraft:stone_button[face=floor,facing=west,powered=false]")
    for (x, y, z) in list(world):
        if (x, y - 1, z) not in world:
            world[(x, y - 1, z)] = "minecraft:smooth_stone"
    return world, (2, 0, 0)
