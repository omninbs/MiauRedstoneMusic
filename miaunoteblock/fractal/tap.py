"""抽头延迟线：移植参考项目 ``layout/tap.rs`` 的 chain + bus。

一个 gap 被拆成「chain（tick 延迟）」+「bus（把脉冲并到 port 行）」；
port 行在 z=0，依次收集 offset 0 与每个 tap 的输出，送到播放线起点。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Tuple

from .bricks import (chain_block, observer, redstone_torch, repeater,
                     wire_state)

Coord = Tuple[int, int, int]


def _wire(north: str, south: str, power: int = 0) -> str:
    return wire_state("none", "none", north, south, power)


@dataclass
class Bus:
    front: int
    back: int

    @staticmethod
    def lane(delay: int) -> str:
        if delay == 0:
            return _wire("side", "side")
        return repeater(delay, "north")

    def size(self):
        return 1, 4, 2

    def block_at(self, pos: Coord) -> Optional[str]:
        x, y, z = pos
        if (z, y) == (0, 2):
            return self.lane(self.front)
        if (z, y) == (1, 2):
            return self.lane(self.back)
        if y == 1:
            return chain_block()
        return None


@dataclass
class Chain:
    delay: int

    def columns(self) -> int:
        return ((self.delay - 2) // 8) + 3

    def size(self):
        return self.columns(), 4, 2

    def block_at(self, pos: Coord) -> Optional[str]:
        x, y, z = pos
        columns, delay = self.columns(), self.delay
        back = columns + 1 - x
        res = (delay + 6) % 8 + 1
        dust = _wire("side", "side", 15)
        east = lambda d: repeater(d, "east")
        west = lambda d: repeater(d, "west", powered=True)

        if y == 1 or (x, z, y) in ((0, 0, 2),) or (back == 2 and z == 1 and y == 2):
            return chain_block()
        if (x, z, y) == (0, 1, 2):
            return redstone_torch(False, facing="south")
        if back == 2 and z == 0 and y == 2:
            return redstone_torch(True, facing="south")
        if back >= 4 and x >= 2 and z == 0 and y == 2:
            return west(4)
        if back >= 4 and x == 1 and z == 0 and y == 2:
            return west(3)
        if back >= 3 and x >= 2 and z == 1 and y == 2:
            return east(4)
        if back == 3 and x == 1 and z == 1 and y == 2:
            return east(min(delay - 2, 4))
        if back >= 4 and x == 1 and z == 1 and y == 2:
            return east(min(res, 4))
        if back == 3 and x == 1 and z == 0 and y == 2:
            if delay < 7:
                return dust
            return west(min(delay - 6, 4))
        if back == 3 and x >= 2 and z == 0 and y == 2:
            if res < 5:
                return dust
            return west(res - 4)
        return None


@dataclass
class Tap:
    chain: Chain
    bus: Bus

    @classmethod
    def row(cls, delay: int) -> "Tap":
        out = True
        taken = min(delay - 3, 4 if out else 8)
        back = max(taken - 4, 0 if out else 1)
        return cls(Chain(delay - taken), Bus(taken - back, back))

    def size(self):
        cx, cy, cz = self.chain.size()
        bx, by, bz = self.bus.size()
        return cx + bx, max(cy, by), max(cz, bz)

    def block_at(self, pos: Coord) -> Optional[str]:
        cx, cy, cz = self.chain.size()
        block = self.chain.block_at(pos)
        if block is not None:
            return block
        return self.bus.block_at((pos[0] - cx, pos[1], pos[2]))


class TapLine:
    """一条抽头延迟线：port 在 z=0，taps 在 z>=1。"""

    def __init__(self, offsets: List[int], has_switch: bool = False):
        self.taps: List[Tap] = []
        prev = 0
        for tick in offsets:
            gap = tick - prev
            prev = tick
            if gap > 0:
                self.taps.append(Tap.row(gap))
        if not self.taps:
            self.taps.append(Tap.row(4))
        self.has_switch = has_switch
        inner_x = max(tap.size()[0] for tap in self.taps)
        inner_z = 2 * (len(self.taps) - 1) + 2
        self.inner = (inner_x, 4, inner_z)
        self.width = max(inner_x, 5 if has_switch else 2)
        self.size_value = (self.width, 4, inner_z + 1)

    def size(self):
        return self.size_value

    def _port(self, pos: Coord) -> Optional[str]:
        x, y, z = pos
        easting = self.width - x - 1
        if (easting, y) == (1, 3):
            return redstone_torch(True)
        if (easting, y) in ((0, 1), (1, 2)):
            return chain_block()
        if (easting, y) == (0, 2):
            # 对应 Rust `port_wire()`：east 恒连；带 switch 时向西接
            # 开关链，不带 switch 时向南接第一条 bus。
            if self.has_switch:
                return wire_state("side", "side", "none", "none", 0)
            return wire_state("none", "side", "none", "side", 0)
        if self.has_switch and 1 <= easting <= 4 and y == 1:
            return chain_block()
        if self.has_switch and (easting, y) == (2, 2):
            return repeater(4, "east")
        if self.has_switch and (easting, y) == (3, 2):
            return observer("west")
        if self.has_switch and (easting, y) == (4, 2):
            return "minecraft:note_block[instrument=basedrum,note=0,powered=false]"
        if not self.has_switch and (easting, y) == (1, 0):
            return chain_block()
        if not self.has_switch and (easting, y) == (1, 1):
            return redstone_torch(False)
        return None

    def block_at(self, pos: Coord) -> Optional[str]:
        x, y, z = pos
        if z == 0:
            return self._port(pos)
        # taps 沿 z=2i，x 方向 Reverse(Easting)
        index = (z - 1) // 2
        if z - 1 < 0 or z - 1 >= self.inner[2] or index >= len(self.taps):
            return None
        tap = self.taps[index]
        local_z = (z - 1) - 2 * index
        # Rust: pos - anchor( width-inner_x, 0, 1 )，再 Reverse(Easting)
        shifted = x - (self.width - self.inner[0])
        local_x = self.inner[0] - 1 - shifted
        if local_x < 0:
            return None
        return tap.block_at((local_x, y, local_z))
