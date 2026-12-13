"""compact 排版：把蛇形竹节行横向堆叠成一条可变长的紧凑音轨。

对应 ``nbs-fractal`` 的 ``layout/compact.rs``。每条音轨的方块占用
``(宽度-2) × 行数 + 3`` 的 X 跨度，Y 方向 3 格，Z 方向为每行 2×列数。
"""

from __future__ import annotations

from typing import List, Optional, Tuple

from .bamboo import RowLayout, plan_rows


class CompactLine:
    """一条紧凑音轨：若干行沿 +X 方向并排，相邻行重叠 2 列。"""

    def __init__(self, rows: List[RowLayout], width: int = 5):
        self.rows = rows
        self.width = width
        # 行间 pitch = width-2：第 i 行 turn 的右端与第 i+1 行 turn 的左端
        # 重叠 2 列，抬升粉正好从上一行接进下一行；竹节本身（3 宽）不重叠。
        self.pitch_x = max(3, width - 2)
        self.clip_x = 0
        max_z = max((row.size()[2] for row in rows), default=0)
        self.max_z = max_z

    def size(self) -> Tuple[int, int, int]:
        if not self.rows:
            return 0, 0, 0
        return self.pitch_x * (len(self.rows) - 1) + self.width, 3, self.max_z

    def block_at(self, pos: Tuple[int, int, int]) -> Optional[str]:
        x, y, z = pos
        inner_x = x
        if inner_x < 0 or z < 0:
            return None
        top = inner_x // self.pitch_x
        for index in (top, top - 1):
            if index < 0 or index >= len(self.rows):
                continue
            local_x = inner_x - index * self.pitch_x
            if not 0 <= local_x < self.width:
                continue
            block = self.rows[index].block_at((local_x, y, z))
            if block is not None:
                return block
        return None


class MultiCompact:
    """多条紧凑音轨沿 X 并排，共用 4 格高度。

    旧实现沿 Y 每 4 格堆叠：包围盒高度 = 4×线数，而宽度只取最长线，
    大量空间被空气占据。沿 X 并排后，总宽度 = 各线宽度之和、高度恒为 4，
    边界体积从 ``max(X)×4n×Z`` 降到 ``sum(X)×4×Z``，通常小 2–3 倍。
    """

    def __init__(self, lines: List[CompactLine], full_floor: bool = False):
        self.lines = lines
        self.full_floor = full_floor
        self.offsets: List[int] = []
        cursor = 0
        for line in lines:
            self.offsets.append(cursor)
            cursor += line.size()[0]
        self.total_x = cursor

    def size(self) -> Tuple[int, int, int]:
        if not self.lines:
            return 0, 0, 0
        depth = max(line.size()[2] for line in self.lines)
        return self.total_x, 4, depth

    def _line_at(self, x: int):
        index = 0
        for i, offset in enumerate(self.offsets):
            if offset <= x:
                index = i
            else:
                break
        if index >= len(self.lines):
            return None, 0
        return self.lines[index], self.offsets[index]

    def block_at(self, pos: Tuple[int, int, int]) -> Optional[str]:
        x, y, z = pos
        line, offset = self._line_at(x)
        if line is None:
            return None
        if y == 0:
            # 只给沙子（贝斯底座）补支撑；其它位置留空气，省掉整层地板
            below = line.block_at((x - offset, 0, z))
            if below is not None and below.startswith("minecraft:sand"):
                return "minecraft:gray_stained_glass"
            return None
        if y < 1 or y > 3:
            return None
        return line.block_at((x - offset, y - 1, z))


def build_lines(streams: List[List[Tuple[int, tuple]]],
                coarse: Optional[int] = None,
                wrap: Optional[int] = 16,
                gap: int = 0,
                width: int = 4) -> List[CompactLine]:
    lines = []
    for notes in streams:
        rows = plan_rows(notes, coarse, wrap)
        # 行宽补足（TurnTemplate 在 plan_rows 里用 4；按需覆盖）
        for row in rows:
            row.turn.width = width
        lines.append(CompactLine(rows, width))
    return lines
