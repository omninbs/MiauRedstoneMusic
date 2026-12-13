"""整曲生成：把 NBS 直接铺成完整的线性结构（按 tick 拆成多条 lane）。

这是「完整歌曲」的基线布局：

* 1 个歌曲 tick = 2 格 X（1 中继器 + 1 音符列）；
* 每列最多 3 个并排音符（中心被中继器强充能，两侧被中心激活）；
* 同一 tick 超过 3 个音时拆到多条 lane，lane 沿 Z 每 4 格一条；
* 每条 lane 的起点是一个红石块（``launch``），Paper 用 ``--launch`` 注入，
  真实粘贴时 WorldEdit 的物理更新会启动它。

延音折叠、分支等优化暂不接入，先保证「完整歌、每个 tick 都对」。
"""

from __future__ import annotations

import collections
from typing import Dict, List, Optional, Sequence, Tuple

from ..bricks import note_block, repeater
from ..nbs import Song
from .patterns import SUPPORT, note_column

Coord = Tuple[int, int, int]
Tone = Tuple[int, int]


def split_lanes(notes: Sequence, max_ticks: int, per_tick: int = 3
                ) -> Tuple[List[Dict[int, List[Tone]]], int]:
    """把音符按 tick 分配成若干 lane（每条 lane 每 tick 最多 ``per_tick`` 音）。"""
    by_tick: Dict[int, List[Tone]] = collections.defaultdict(list)
    for note in notes:
        if note.tick >= max_ticks:
            continue
        by_tick[note.tick].append((note.instrument, note.key))
    lanes: List[Dict[int, List[Tone]]] = []
    for tick in range(max_ticks):
        tones = sorted(by_tick.get(tick, []))
        for index in range(0, len(tones), per_tick):
            lane_index = index // per_tick
            while len(lanes) <= lane_index:
                lanes.append({})
            lanes[lane_index][tick] = tones[index:index + per_tick]
    return lanes, max_ticks


def build_linear_song(song: Song, max_ticks: int = 1200,
                      per_tick: int = 3, lane_gap: int = 4,
                      include_launch: bool = True
                      ) -> Tuple[Dict[Coord, str], List[Coord], dict]:
    """生成整首歌的线性结构；返回 ``(world, launch, stats)``。"""
    ticks = min(max_ticks, max((n.tick for n in song.notes), default=0) + 1)
    lanes, _ = split_lanes(song.notes, ticks, per_tick)
    world: Dict[Coord, str] = {}
    launch: List[Coord] = []
    for lane_index, lane in enumerate(lanes):
        z0 = lane_index * lane_gap
        for tick in range(ticks):
            x = -2 * tick
            world[(x, 0, z0)] = repeater(1, "west")
            world[(x, 0 - 1, z0)] = SUPPORT
            tones = lane.get(tick)
            if tones:
                world.update(note_column(x - 1, 0, z0, tones))
            else:
                # 空 tick 必须有导电占位块，否则下一个中继器的输入侧是空气，
                # 整条链会在第一个空 tick 断掉（Paper 实测：tick 15 后全断）。
                # 占位块是普通方块，不需要底座。
                world[(x - 1, 0, z0)] = SUPPORT
        launch.append((1, 0, z0))
        if include_launch:
            world[(1, 0, z0)] = "minecraft:redstone_block"
    # 不再给所有方块补底座：harp 音符、占位块都可以悬空，
    # 只有中继器的支撑在循环里已放好（否则 smooth_stone 会占 2/3 体积）。
    stats = {
        "ticks": ticks,
        "lanes": len(lanes),
        "notes": sum(len(t) for lane in lanes for t in lane.values()),
        "note_blocks": sum(1 for b in world.values()
                           if b.startswith("minecraft:note_block")),
        "blocks": len(world),
    }
    return world, launch, stats
