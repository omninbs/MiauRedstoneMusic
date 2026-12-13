"""铜灯压缩排版（实验）。

参考项目的 ``CopperLayout`` 仍是 ``todo!()``；这里实现它的骨架：

- 底部是 :class:`~.controller.Controller`，把时钟分成 1/2/4/8 四路；
- 每路时钟接一条线性播放线（ClkHead / BulbHead / SynthHead + 延迟线）；
- 播放线按「一个时钟周期内的音符序列」排列，因此适合循环片段：
  clk2 线上的音符每 2 rt 重复一次，clk4 每 4 rt，clk8 每 8 rt。

对非循环歌曲，重复触发会让段落持续循环；因此该排版默认不启用，
只作为 ``--copper`` 实验模式，与参考项目的「重复结构」研究定位一致。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Sequence, Tuple

from .bamboo import Joint
from .bricks import chain_block, instrument_block, note_block, repeater
from .compact import CompactLine
from .controller import BulbHead, ClkHead, Controller, SynthHead
from .render import render

Coord = Tuple[int, int, int]


def _linear_track(notes: Sequence[Tuple[int, tuple]], period: int) -> CompactLine:
    """把一条时钟流的音符铺成线性延迟线（每 tick 2 格：中继器 + 音符盒）。

    这与 ``curve`` 的 ABAB 相同，只是时间单位是时钟周期而不是每 tick。
    返回一个只用于 ``size``/``block_at`` 的轻量布局对象。
    """
    return _LinearTrack(notes, period)


class _LinearTrack:
    """一路时钟的播放线：首列接播放头，之后每 tick 一个音符盒。"""

    def __init__(self, notes: Sequence[Tuple[int, tuple]], period: int):
        self.notes = list(notes)
        self.period = max(1, int(period))
        self._map = {}
        for tick, tone in self.notes:
            self._map[int(tick)] = tone

    def size(self) -> Coord:
        if not self.notes:
            return 0, 0, 0
        last = max(tick for tick, _ in self.notes)
        return (last // self.period + 1) * 2 + 1, 3, 1

    def block_at(self, pos: Coord) -> Optional[str]:
        x, y, z = pos
        if z != 0:
            return None
        if x == 0:
            # 接入播放头的链块
            return chain_block() if y in (0, 1) else None
        index, phase = divmod(x - 1, 2)
        tick = index * self.period
        if phase == 0:
            return chain_block() if y == 0 else repeater(1, "east")
        if y == 0:
            tone = self._map.get(tick)
            return instrument_block(tone, chain_block())
        if y == 1:
            tone = self._map.get(tick)
            return note_block(tone, chain_block())
        return None


@dataclass
class CopperLayout:
    """控制器 + 至多五路时钟播放线。"""

    clk1: Sequence[Tuple[int, tuple]] = ()
    clk2: Sequence[Tuple[int, tuple]] = ()
    clk4: Sequence[Tuple[int, tuple]] = ()
    clk8_rise: Sequence[Tuple[int, tuple]] = ()
    clk8_fall: Sequence[Tuple[int, tuple]] = ()
    delay: int = 8
    clk2_inverted: bool = False
    clk4_inverted: bool = False

    def __post_init__(self):
        self.controller = Controller(self.delay, self.clk2_inverted,
                                     self.clk4_inverted)
        streams = [
            (self.clk1, 1, "clk1"),
            (self.clk2, 2, "clk2"),
            (self.clk4, 4, "clk4"),
            (self.clk8_rise, 8, "clk8_rise"),
            (self.clk8_fall, 8, "clk8_fall"),
        ]
        self.layers = []
        for stream, period, kind in streams:
            if stream:
                self.layers.append((kind, _linear_track(stream, period), period))

    def size(self) -> Coord:
        width = 19
        height = 3
        depth = 3
        for index, (_, track, _) in enumerate(self.layers):
            size = track.size()
            width = max(width, 19 + 3 + size[0])
            height = max(height, 4 + 6 * index + 3)
            depth = max(depth, size[2])
        return width, height, depth

    def block_at(self, pos: Coord) -> Optional[str]:
        x, y, z = pos
        if x < 19 and y < 3 and z < 3:
            return self.controller.block_at((x, y, z))
        for index, (kind, track, _) in enumerate(self.layers):
            base_y = 4 + 6 * index
            if not base_y <= y < base_y + 3:
                continue
            local_y = y - base_y
            if 19 <= x < 22:
                head_local = (x - 19, local_y, z)
                if kind == "clk1":
                    head = ClkHead(None)
                elif kind in ("clk2", "clk4"):
                    head = BulbHead(None)
                else:
                    head = SynthHead((Joint("node", 0, (None, None, None), False, True),
                                      Joint("node", 0, (None, None, None), False, True)))
                return head.block_at(head_local)
            if x >= 22:
                return track.block_at((x - 22, local_y, z))
        return None


def render_copper(layout: CopperLayout) -> dict:
    return render(layout)


# ── 延音压缩规划 ────────────────────────────────────────────

def _runs(notes: Sequence[Tuple[int, tuple]]) -> List[Tuple[int, int, tuple]]:
    """把音符流切成「同音色同音高、tick 连续」的重复段。

    返回 ``(start_tick, length, tone)``。长度 1 的段也算，便于统一下游。
    """
    ordered = sorted(notes, key=lambda item: item[0])
    runs: List[Tuple[int, int, tuple]] = []
    index = 0
    while index < len(ordered):
        tick, tone = ordered[index]
        end = index + 1
        while (end < len(ordered) and ordered[end][0] == ordered[end - 1][0] + 1
               and ordered[end][1][:2] == tone[:2]):
            end += 1
        runs.append((tick, end - index, tone))
        index = end
    return runs


def plan_streams(notes: Sequence[Tuple[int, tuple]],
                 max_period: int = 8
                 ) -> dict:
    """按重复周期把音符分到 1/2/4/8 时钟流，压缩伪延音。

    长度 ≥ 3 的连续重复段用「一个音符盒 + 对应分频时钟」表示，其余音符
    进入 1clk 流。返回 ``{"clk1": [...], "clk2": [...], ...}``；每条流是
    一个周期内的 ``(tick, tone)`` 序列（tick 已除以周期）。
    """
    streams = {1: [], 2: [], 4: [], 8: [], "clk8_fall": []}
    for start, length, tone in _runs(notes):
        if length >= 3:
            period = 1
            for candidate in (2, 4, 8):
                if candidate <= max_period and length >= candidate * 2:
                    period = candidate
            streams[period].append((start // period, tone))
        else:
            order = start
            streams[1].append((order, tone))
    return {
        "clk1": sorted(streams[1]),
        "clk2": sorted(streams[2]),
        "clk4": sorted(streams[4]),
        "clk8_rise": sorted(streams[8]),
        "clk8_fall": streams["clk8_fall"],
    }

