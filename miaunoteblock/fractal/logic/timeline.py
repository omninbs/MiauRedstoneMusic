"""脉冲时间轴：每歌曲 tick 一个干净脉冲，折叠进 100×100×100。

复用（一个音符盒播多音）必须先有一条**可信的节拍线**：第 k 个 tick 在哪、
怎么取脉冲。之前两条路都失败了：

* 「中继器 → 音符盒 → 中继器」：音符盒不是稳定的传导件，Paper 回放时链在
  第一行之后就断了（实测只响 3 个音）；
* 「中继器 → 粉 → 音符」同时当链：粉不能充能方块，链走不通。

本模块改用经典节拍链：**中继器与红石粉交替**，间距 2 格::

    (x, y, z) 中继器 ──► (x±1, y, z) 粉 ──► (x∓2, y, z) 中继器 …

* 中继器给 2gt、粉给 0gt → 每 tick 正好 2gt；
* 中继器能直接读相邻的粉，所以链不会再断；
* 粉的四向都空着，行尾可以**纯粉 0 延迟转向**（抬到下一行所在 y），
  不改变节奏。

每 tick 的粉就是「该 tick 的脉冲」，复用结构只要在这根粉上挂读头即可
（``tap`` 参数会在粉的北侧放一个音符盒做自检）。
"""

from __future__ import annotations

from typing import Dict, List, Tuple

from ..bricks import note_block, repeater
from ..nbs import Song
from .patterns import SUPPORT

Coord = Tuple[int, int, int]


def _dust(east="none", west="none", north="none", south="none") -> str:
    return (f"minecraft:redstone_wire[east={east},north={north},"
            f"power=0,south={south},west={west}]")


def build_timeline(ticks: int, ticks_per_row: int = 48, lane_gap: int = 4,
                   lanes: int = 1, tap: bool = True,
                   include_launch: bool = True
                   ) -> Tuple[Dict[Coord, str], List[Coord], dict]:
    """生成 ``lanes`` 条可独立启动的脉冲时间轴。

    返回 ``(world, launch, stats)``；``launch`` 是每条时间轴入口的红石块坐标。
    """
    world: Dict[Coord, str] = {}
    launch: List[Coord] = []
    T = max(2, int(ticks_per_row))
    rows = (ticks + T - 1) // T
    for lane in range(lanes):
        z0 = lane * lane_gap
        for row in range(rows):
            y = 2 * row
            l2r = row % 2 == 1
            start = row * T
            count = min(T, ticks - start)
            sign = 1 if l2r else -1
            for j in range(count):
                x = -2 * (count - 1 - j) if l2r else -2 * j
                px = x + sign
                world[(x, y, z0)] = repeater(1, "east" if l2r else "west")
                world[(x, y - 1, z0)] = SUPPORT
                # 粉两侧都要连：一侧接上游中继器输出，另一侧要「指向」
                # 下游中继器的背面，否则下游中继器收不到（Paper 实测）。
                world[(px, y, z0)] = _dust(
                    east="side", west="side", north="side", south="side")
                if tap:
                    # 自检：每 tick 一个音符盒，应该逐 tick 各响一次
                    world[(px, y, z0 - 1)] = note_block(
                        (0, 33, 100, 100), None)
                if row < rows - 1 and j == count - 1:
                    # 行尾：粉向南 1 格 → 抬两格 → 回行首中继器背面
                    world[(px, y, z0 + 1)] = _dust(north="side", south="side")
                    world[(px, y + 1, z0 + 1)] = _dust(
                        north="side", south="side")
                    world[(px, y + 2, z0 + 1)] = _dust(
                        north="side", south="side")
                    world[(px, y + 2, z0 + 2)] = _dust(
                        north="side", south="side")
                    world[(px, y + 2, z0 + 3)] = _dust(
                        north="side", south="side",
                        east="side" if sign < 0 else "none",
                        west="side" if sign > 0 else "none")
            head_x = -2 * (count - 1) if l2r else 0
            if row == 0:
                entry = (head_x + 1, y, z0)
                if include_launch:
                    # 按钮而不是红石块：Paper 注入红石块不产生方块更新，
                    # 中继器不会启动；按钮点击一定触发（已实测）。
                    world[entry] = (
                        "minecraft:stone_button[face=floor,facing=west,"
                        "powered=false]")
                    world[(entry[0], y - 1, z0)] = SUPPORT
                launch.append(entry)
    stats = {"ticks": ticks, "lanes": lanes, "ticks_per_row": T,
             "rows": rows, "blocks": len(world)}
    return world, launch, stats


def build_song_timeline(song: Song, max_ticks: int = 1200,
                        ticks_per_row: int = 48, lane_gap: int = 4,
                        lanes: int = 1, tap: bool = True
                        ) -> Tuple[Dict[Coord, str], List[Coord], dict]:
    """按歌曲长度建时间轴（供复用结构挂读头）。"""
    ticks = min(max_ticks, max((n.tick for n in song.notes), default=0) + 1)
    return build_timeline(ticks, ticks_per_row=ticks_per_row,
                          lane_gap=lane_gap, lanes=lanes, tap=tap)
