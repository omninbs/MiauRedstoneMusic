"""把 compact 排版串成完整世界，并给出统计/期望音符。"""

from __future__ import annotations

from typing import Dict, List, Tuple

from .compact import MultiCompact, build_lines
from .nbs import Song, split_lines
from .render import count_blocks, render


def build_compact_world(song: Song, wrap=16, width=5, per_tick=2,
                        coarse=None, full_floor: bool = True):
    """生成 compact 世界，返回 ``(world, stats)``。"""
    if per_tick and per_tick > 0:
        streams = split_lines(song.notes, per_tick)
    else:
        # 单流：同一 tick 的多个音符交给 compact 的零延迟粉串联，
        # 不再按 3 音拆成多条带（体积约等于参考 compact）。
        streams = [[(note.tick, note.tone) for note in
                    sorted(song.notes, key=lambda n: (n.tick, n.layer, n.key))]]
    lines = build_lines(streams, coarse=coarse, wrap=wrap, width=width)
    layout = MultiCompact(lines, full_floor=full_floor)
    world = render(layout)
    counts = count_blocks(world)
    stats = {
        "lines": streams,
        "layout": layout,
        "counts": counts,
        "notes": len(song.notes),
    }
    return world, stats


def expected_notes(song: Song) -> List[Tuple[int, int, int]]:
    """按重采样后的时间排序，返回 ``(tick, instrument, pitch)``。

    pitch 用音符盒 0–24 的编号，便于和模拟器事件直接比对。
    """
    result = []
    for note in sorted(song.notes, key=lambda n: (n.tick, n.layer, n.key)):
        result.append((note.tick, note.instrument, (note.key - 33) % 25))
    return result
