"""铜灯时钟控制器与播放头（移植自 ``nbs-fractal`` 的 ``layout/copper.rs``）。

控制器是一个 4 位二进制计数器：

- 红石火把时钟链每 ``delay`` 个红石 tick 翻转一次；
- 四个氧化铜灯作为 T 触发器，逐级二分频，得到 1/2/4/8 的时钟；
- 比较器读取铜灯状态并驱动下一级，火把在需要反相的级上取反。

参考项目里 ``CopperLayout`` 仍是 ``todo!()``；这里先把已实现的
``ControllerTemplate`` 与三个播放头（ClkHead / BulbHead / SynthHead）
完整搬过来，作为铜灯压缩排版的硬件基础。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Tuple

from .bamboo import Joint
from .bricks import (chain_block, comparator, copper_bulb, cut_copper, lever,
                     redstone_torch, repeater, wire_state)

Coord = Tuple[int, int, int]


def _wire(west: str, east: str, north: str, south: str, power: int) -> str:
    return wire_state(west, east, north, south, power)


@dataclass
class Controller:
    """固定控制器：``delay`` 是半个时钟周期（红石 tick，3–45）。"""

    delay: int
    clk2_inverted: bool = False
    clk4_inverted: bool = False

    def __post_init__(self):
        if not 3 <= self.delay <= 45:
            raise ValueError("铜灯时钟的半周期必须在 3–45 rt")
        self.lit = {
            (False, False): [False, False, False, False],
            (False, True): [False, False, True, False],
            (True, False): [False, True, True, True],
            (True, True): [False, True, True, False],
        }[(self.clk2_inverted, self.clk4_inverted)]

    def size(self) -> Coord:
        return 19, 3, 3

    def _bulb_unit(self, local_x: int) -> Optional[str]:
        stage, local = local_x // 4, local_x % 4
        lit = self.lit[stage]
        inverted = (self.clk2_inverted if stage == 0 else
                    self.clk4_inverted if stage == 1 else False)
        if local == 0:
            return copper_bulb(lit)
        if (local == 1 and inverted) or (local == 2 and not inverted):
            return comparator("west", powered=lit)
        if local == 3 and inverted:
            return redstone_torch(not lit, facing="east")
        return cut_copper()

    def _top(self, pos: Coord) -> Optional[str]:
        x, y, z = pos

        def ladder(px: int) -> str:
            west = "side" if px > 1 else "none"
            north = "side" if px == 5 else "none"
            south = "side" if px in (1, 5) else "none"
            return _wire(west, "side", north, south, 15 - abs(px - 5))

        if z == 1 and 1 <= x <= 17:
            return ladder(x)
        if (z, x) == (0, 5):
            return _wire("none", "none", "side", "side", 14)
        if (z, x) == (2, 1):
            return _wire("none", "none", "side", "side", 10)
        if (z, x) == (2, 5):
            return lever()
        return None

    def _clock(self, pos: Coord) -> Optional[str]:
        x, y, z = pos
        end = 6 + (self.delay + 2) // 4

        def chain(px: int) -> str:
            delay = min(4, self.delay - 1 - 4 * (px - 6))
            return repeater(delay, "west")

        if x == 5:
            return cut_copper()
        if y == 0 and 5 <= x <= end:
            return cut_copper()
        if y == 1 and 6 <= x < end:
            return chain(x)
        if y == 1 and x == end:
            return redstone_torch(False, facing="north")
        return None

    def block_at(self, pos: Coord) -> Optional[str]:
        x, y, z = pos
        if y == 2:
            return self._top(pos)
        if z == 0:
            return self._clock(pos)
        if y == 1 and z == 2 and 5 <= x <= 17:
            return self._bulb_unit(x - 5)
        return cut_copper() if 1 <= x <= 17 else None


@dataclass
class ClkHead:
    """1clk 播放头：用中继器从中继器时钟链直接取脉冲。"""

    start: Optional[Joint] = None

    def size(self) -> Coord:
        return 3, 3, 2

    def block_at(self, pos: Coord) -> Optional[str]:
        x, y, z = pos
        if (z, y, x) == (0, 0, 1):
            return chain_block()
        if (z, y, x) == (0, 1, 1):
            stem = max(1, self.start.stem if self.start else 1)
            return repeater(stem, "south")
        return self.start.block_at(pos) if self.start else None


@dataclass
class BulbHead:
    """2clk / 4clk 播放头：比较器读取铜灯输出。"""

    start: Optional[Joint] = None

    def size(self) -> Coord:
        return 3, 3, 2

    def block_at(self, pos: Coord) -> Optional[str]:
        x, y, z = pos
        if (z, y, x) == (0, 0, 1):
            return chain_block()
        if (z, y, x) == (0, 1, 1):
            return comparator("north")
        return self.start.block_at(pos) if self.start else None


@dataclass
class SynthHead:
    """8clk 播放头：把两个半周期的铜灯输出用一个反相器合起来。"""

    halves: Tuple[Joint, Joint]

    def size(self) -> Coord:
        return 7, 3, 2

    def block_at(self, pos: Coord) -> Optional[str]:
        x, y, z = pos
        if (z, y, x) in ((0, 0, 1), (0, 0, 5)):
            return chain_block()
        if (z, y, x) in ((0, 1, 1), (0, 1, 5)):
            return comparator("north")
        if z == 1 and 2 <= x <= 4:
            if y == 0:
                return chain_block()
            if y == 1 and x == 2:
                return repeater(1, "west")
            if y == 1 and x == 3:
                return _wire("side", "side", "none", "none", 0)
            if y == 1 and x == 4:
                return redstone_torch(True, facing="west")
            return None
        local = (x % 4, y, z)
        return self.halves[1 if x > 3 else 0].block_at(local)
