"""折叠时间轴：把线性时间轴无损折进 100×100×100，作为「真·复用」的基座。

线性版每 tick 占 2 格 X（中继器 + 音符列，3 音靠「中继器强充能中心音符、
两侧音符借充能方块」——Paper 已全曲验证）。708 tick 就是 1417 格，放不下。
折叠有两条硬约束：

1. **转向不能引入延迟**：否则每折一次慢 2gt，节奏会听出来；
2. **三条音必须保持线性版的充能机制**：一旦把中继器换成粉，侧音就哑
   （第一版 folded 丢 16 音就是这个原因）。

所以：行内单元原样保留（中继器 + note_column），行尾**仍是中继器**；
转向粉从行尾音符盒旁边的空格取信号——该音符盒被中继器强充能，粉读它
得到 15，粉本身 0 延迟，直接灌进下一行行首中继器的背面格::

    (x-2, z) 粉 → (x-2, z+1) → (x-2, z+2) → (x-2, z+3) → (x-1, z+3)
                                                            ↑ 行首中继器背面

时序：tick k 中继器 ``2k`` 高 → 音符 ``2k`` 响；行尾中继器 ``2k`` 高 →
粉 0gt → 下一行行首中继器 ``2k+2`` 高 → 音符 ``2k+2`` 响。逐 tick 对齐。

坐标（单 lane，T = ticks_per_row）：

* 行 r 在 ``y = 2r``、``z = 3r``，方向逐行反转（蛇形）；
* 偶行（−X）：tick j 中继器 ``x = -2j``，音符列 ``x-1``；
* 奇行（+X）：tick j 中继器 ``x = -2(T-1-j)``，音符列 ``x+1``；
* 转向粉在行尾 ``x∓2`` 列，占 ``z+1..z+3``。

多 lane 沿 Z 每 4 格一条；真正复用后 lane 数不再影响体积（音符盒共享），
这一步只保证「时间轴上任意 tick 都能取出干净的 2gt 脉冲」。
"""

from __future__ import annotations

from typing import Dict, List, Tuple

from ..bricks import repeater
from ..nbs import Song
from .patterns import SUPPORT, note_column
from .song import split_lanes

Coord = Tuple[int, int, int]


def _dust(east="none", west="none", north="none", south="none") -> str:
    return (f"minecraft:redstone_wire[east={east},north={north},"
            f"power=0,south={south},west={west}]")


def build_folded_song(song: Song, max_ticks: int = 1200,
                      per_tick: int = 3, ticks_per_row: int = 48,
                      lane_gap: int = 4, include_launch: bool = True
                      ) -> Tuple[Dict[Coord, str], List[Coord], dict]:
    """生成折叠时间轴（带音符）；返回 ``(world, launch, stats)``。"""
    ticks = min(max_ticks, max((n.tick for n in song.notes), default=0) + 1)
    lanes, _ = split_lanes(song.notes, ticks, per_tick)
    world: Dict[Coord, str] = {}
    launch: List[Coord] = []
    T = max(2, int(ticks_per_row))
    for lane_index, lane in enumerate(lanes):
        z0 = lane_index * lane_gap
        rows = (ticks + T - 1) // T
        for row in range(rows):
            y = 2 * row
            l2r = row % 2 == 1
            start = row * T
            count = min(T, ticks - start)
            for j in range(count):
                tick = start + j
                x = -2 * (count - 1 - j) if l2r else -2 * j
                nx = x + 1 if l2r else x - 1
                tones = lane.get(tick)
                world[(x, y, z0)] = repeater(1, "east" if l2r else "west")
                world[(x, y - 1, z0)] = SUPPORT
                if tones:
                    world.update(note_column(nx, y, z0, tones))
                else:
                    world[(nx, y, z0)] = SUPPORT
                if row < rows - 1 and j == count - 1:
                    # 行尾转向：粉从行尾音符盒旁取信号（0 延迟），
                    # 沿 z 走两格后抬到下一行所在 y，再横移进行首中继器背面。
                    sign = 1 if l2r else -1
                    tx = x + 2 * sign
                    world[(tx, y, z0)] = _dust(
                        south="side",
                        east="side" if sign > 0 else "none",
                        west="none" if sign > 0 else "side")
                    world[(tx, y, z0 + 1)] = _dust(north="side", south="side")
                    world[(tx, y + 1, z0 + 1)] = _dust(north="side", south="side")
                    world[(tx, y + 2, z0 + 1)] = _dust(north="side", south="side")
                    world[(tx, y + 2, z0 + 2)] = _dust(north="side", south="side")
                    world[(tx, y + 2, z0 + 3)] = _dust(
                        north="side", south="none",
                        east="side" if sign > 0 else "none",
                        west="none" if sign > 0 else "side")
                    world[(tx - sign, y + 2, z0 + 3)] = _dust(
                        east="side" if sign < 0 else "none",
                        west="none" if sign < 0 else "side")
            head_x = -2 * (count - 1) if l2r else 0
            if row == 0:
                if include_launch:
                    world[(head_x + 1, y, z0)] = "minecraft:redstone_block"
                launch.append((head_x + 1, y, z0))
    stats = {
        "ticks": ticks,
        "lanes": len(lanes),
        "ticks_per_row": T,
        "rows": (ticks + T - 1) // T,
        "notes": sum(len(t) for lane in lanes for t in lane.values()),
        "note_blocks": sum(1 for b in world.values()
                           if b.startswith("minecraft:note_block")),
        "blocks": len(world),
    }
    return world, launch, stats
