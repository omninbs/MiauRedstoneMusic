"""Tapped 延迟线排版：把 TEC 的重复段接到一条共享延迟链上。

只对 ``span <= min_gap`` 的层启用共享（否则重放脉冲会在布尔延迟线里
合并）。布局：

- 一条共享链沿 X，每 tick 2 格（中继器 + 导体），从 tick 0 到最大偏移；
- 每个 scatter 偏移 ``o`` 在链的导体处抽头（上方红石粉），把脉冲送到
  该偏移的播放段起点；
- 播放段按 kernel 的相对 tick 排列，每 tick 2 格；偏移间隔 >= span，
  各播放段在 X 上互不重叠；
- 同一偏移的多个子段沿 Z 分车道，每格最多 3 个音符盒。

这样重复段的**等待链**只保留一条，音符盒仍按展开数量生成；对
``span > min_gap`` 的层（当前数据集的绝大多数）回退到 linear。
"""

from __future__ import annotations

from typing import Dict, List, Optional, Tuple

from .bricks import chain_block, inst_block, note_block, repeater

Coord = Tuple[int, int, int]


def _tone_of(packed: tuple) -> tuple:
    instrument, key = packed
    return instrument, key, 100, 100


def _split_segments(by_tick: Dict[int, List[tuple]], per_cell: int = 3):
    """把 kernel 按 tick 分组，每格最多 ``per_cell`` 个音符，切成子段。"""
    segments: List[Dict[int, List[tuple]]] = []
    for tick in sorted(by_tick):
        tones = by_tick[tick]
        for start in range(0, len(tones), per_cell):
            chunk = tones[start:start + per_cell]
            index = start // per_cell
            while len(segments) <= index:
                segments.append({})
            segments[index][tick] = chunk
    return segments


def build_layer(layer: dict, origin: Coord = (0, 0, 0),
                notes_by_offset: Optional[Dict[int, Dict[int, List[tuple]]]] = None
                ) -> Dict[Coord, str]:
    """生成一个可行 TEC 层的世界（链 + 抽头 + 各偏移播放段）。

    ``notes_by_offset`` 给出每个偏移实际要生成的音符（已按原谱多重集去重）；
    不提供时直接用 kernel 展开。
    """
    d = layer["d"]
    scatter = [0] + list(layer["scatter"])
    kernel = layer["kernel"]
    if notes_by_offset is not None:
        span = max((tick for group in notes_by_offset.values() for tick in group),
                   default=0)
        # 每个偏移的子段从自己的音符表切分
        per_offset_segments = {
            offset: _split_segments(group)
            for offset, group in notes_by_offset.items()
        }
    else:
        by_tick: Dict[int, List[tuple]] = {}
        for (tick, packed), count in kernel.items():
            by_tick.setdefault(tick, []).extend([packed] * count)
        for tick in by_tick:
            by_tick[tick].sort()
        segments = _split_segments(by_tick)
        span = max(by_tick) if by_tick else 0
    max_offset = max(scatter)
    ox, oy, oz = origin
    world: Dict[Coord, str] = {}

    def put(pos, block):
        world[(pos[0] + ox, pos[1] + oy, pos[2] + oz)] = block

    # 共享链：x=0,2,4,... 中继器；x=1,3,5,... 导体
    chain_end = 2 * max_offset + 1
    for x in range(0, chain_end + 1, 2):
        put((x, 1, 0), repeater(1, "east"))
        put((x + 1, 1, 0), chain_block())
    put((-1, 1, 0), "minecraft:redstone_block")

    # 每个偏移的抽头与播放段
    for offset in scatter:
        x0 = 2 * offset + 1
        offset_segments = (per_offset_segments.get(offset, [])
                           if notes_by_offset is not None else segments)
        if not offset_segments:
            continue
        # 抽头粉：链导体正上方 → back 列 → 各子段 back
        put((x0, 2, 0), "minecraft:redstone_wire"
            "[east=side,north=none,power=0,south=side,west=side]")
        put((x0 - 1, 2, 0), "minecraft:redstone_wire"
            "[east=side,north=none,power=0,south=side,west=none]")
        # back 列：粉向 +Z / -Z 两侧分支，避免长距离衰减到 0
        z_pos = [2 + 3 * (k // 2) for k in range(len(offset_segments)) if k % 2 == 0]
        z_neg = [-2 - 3 * (k // 2) for k in range(len(offset_segments)) if k % 2 == 1]
        for z in range(1, (max(z_pos) if z_pos else 1) + 1):
            put((x0 - 1, 2, z), "minecraft:redstone_wire"
                "[east=none,north=side,power=0,south=side,west=none]")
        for z in range((min(z_neg) if z_neg else -2), 0):
            put((x0 - 1, 2, z), "minecraft:redstone_wire"
                "[east=none,north=side,power=0,south=side,west=none]")
        for k, segment in enumerate(offset_segments):
            z = 2 + 3 * (k // 2) if k % 2 == 0 else -2 - 3 * (k // 2)
            put((x0, 2, z), repeater(1, "east"))
            # 播放段：tick τ 音符格在 x0+1+2τ
            for tick in range(0, span + 1):
                cell_x = x0 + 1 + 2 * tick
                tones = segment.get(tick, [])
                if not tones:
                    put((cell_x, 2, z), chain_block())
                else:
                    middle = tones[0] if len(tones) >= 2 else tones[0]
                    put((cell_x, 2, z), note_block(_tone_of(middle), chain_block()))
                    put((cell_x, 1, z), inst_block(_tone_of(middle), chain_block()))
                    if len(tones) >= 2:
                        put((cell_x, 2, z - 1), note_block(_tone_of(tones[1]), None))
                        put((cell_x, 1, z - 1), inst_block(_tone_of(tones[1]), None))
                    if len(tones) >= 3:
                        put((cell_x, 2, z + 1), note_block(_tone_of(tones[2]), None))
                        put((cell_x, 1, z + 1), inst_block(_tone_of(tones[2]), None))
                # 每 tick 之后一个中继器
                if tick < span:
                    put((cell_x + 1, 2, z), repeater(1, "east"))
    return world


def expected_events(layer: dict) -> List[Tuple[int, tuple]]:
    """TEC 展开后的 ``(相对 tick + offset, tone)`` 列表。"""
    result = []
    offsets = [0] + list(layer["scatter"])
    for offset in offsets:
        for (tick, packed), count in layer["kernel"].items():
            for _ in range(count):
                result.append((offset + tick, packed))
    return sorted(result)


# ── 世界组合 ────────────────────────────────────────────────

def _world_to_commands(world: Dict[Coord, str]):
    for (x, y, z), block in sorted(world.items()):
        yield f"setblock {x} {y} {z} {block}"


def _subtract_covered(notes, layers):
    """从原音符中扣掉 TEC 展开覆盖的部分，返回残余音符。"""
    from collections import Counter
    used = Counter()
    for layer in layers:
        for (tick, packed), count in layer["kernel"].items():
            for offset in [0] + list(layer["scatter"]):
                used[(offset + tick, packed[0], packed[1])] += count
    pool = Counter(used)
    residual = []
    for note in sorted(notes, key=lambda n: (n.tick, n.layer, n.key)):
        key = (note.tick, note.instrument, note.key)
        if pool[key] > 0:
            pool[key] -= 1
        else:
            residual.append(note)
    return residual
