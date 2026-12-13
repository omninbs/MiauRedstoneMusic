"""分层布局：把整曲按 tick 切成若干层，每层独立启动（由调度器按需触发）。

为什么这样比「折叠蛇形」好：

* 折叠需要把一条连续时间轴折回来，**行尾转向**必须无损（0 延迟），这是
  之前一直没跑通的地方；
* 分层的每层是**独立的一段线性链**，层间不需要连续，调度器在正确时间给
  该层一个启动脉冲即可 —— 没有转向问题。

物理约束（用户指出）：**音符盒上方不能有方块**，否则会被闷音。层高必须
取 **3**：层内底座占 `y-1`、音符盒在 `y`、`y+1` 留空；下一层从 `y+3` 起，
它的底座落在 `y+2`，不会压到上一层的音符盒（层高 2 时实测有 793 个闷音）。

体积（每层 `ticks_per_layer` 个 tick，每 tick 2 格 X）：

    X = 2 × ticks_per_layer
    Y = 3 × 层数
    Z = 4 × lane 数

708 tick、50 tick/层 → 100×45×26；1754 tick → 100×72×26；614 tick → 100×39×43。
三层都能进 100×100×100，剩下的是调度器怎么摆。
"""

from __future__ import annotations

from typing import Dict, List, Tuple

from ..bricks import note_block
from ..nbs import Song
from .patterns import SUPPORT, note_column
from .song import split_lanes

Coord = Tuple[int, int, int]

#: 每层 tick 数（X = 2×T，T=50 → 100 格）
DEFAULT_TICKS_PER_LAYER = 50
#: 层高：层内底座占 y-1、音符盒 y、**y+1 必须空**，所以相邻层至少隔 3 格
#: （层高 2 会让下一层的底座正好压在上一层音符盒头顶 → 闷音，实测 793 个）
DEFAULT_LAYER_HEIGHT = 3
#: lane 之间 Z 间距
DEFAULT_LANE_GAP = 4


def build_layered(song: Song, ticks_per_layer: int = DEFAULT_TICKS_PER_LAYER,
                  per_tick: int = 3,
                  layer_height: int = DEFAULT_LAYER_HEIGHT,
                  lane_gap: int = DEFAULT_LANE_GAP,
                  max_ticks: int = 1200,
                  place_launch: bool = False,
                  layer_buttons: bool = False
                  ) -> Tuple[Dict[Coord, str], List[Coord], dict]:
    """分层铺整曲；返回 ``(world, layer_entries, stats)``。

    ``layer_entries[k]`` 是第 k 层的启动点（红石块/调度器输出接这里）。
    """
    ticks = min(max_ticks, max((n.tick for n in song.notes), default=0) + 1)
    lanes, _ = split_lanes(song.notes, ticks, per_tick)
    T = max(4, int(ticks_per_layer))
    layers = (ticks + T - 1) // T
    world: Dict[Coord, str] = {}
    entries: List[Coord] = []
    for lane_index, lane in enumerate(lanes):
        z0 = lane_index * lane_gap
        for layer in range(layers):
            y = layer * layer_height
            start = layer * T
            count = min(T, ticks - start)
            for j in range(count):
                tick = start + j
                x = -2 * j
                world[(x, y, z0)] = (
                    f"minecraft:repeater[delay=1,facing=east,"
                    f"locked=false,powered=false]")
                world[(x, y - 1, z0)] = SUPPORT
                tones = lane.get(tick)
                if tones:
                    world.update(note_column(x - 1, y, z0, tones))
                else:
                    # 空 tick 必须有导电占位，否则下一级中继器输入是空气
                    world[(x - 1, y, z0)] = SUPPORT
            entry = (1, y, z0)
            entries.append(entry)
            if place_launch:
                world[entry] = "minecraft:redstone_block"
            elif layer_buttons:
                # 每层一个按钮：按顺序点一下就能播该层（自动调度器的可靠替代）
                world[entry] = (
                    "minecraft:stone_button[face=floor,facing=west,"
                    "powered=false]")
                world[(entry[0], y - 1, z0)] = SUPPORT
    # 层间只留一层空气：检查音符盒上方是否被别的层占用
    stats = {
        "ticks": ticks,
        "ticks_per_layer": T,
        "layers": layers,
        "lanes": len(lanes),
        "layer_height": layer_height,
        "entries": [list(pos) for pos in entries],
        "blocks": len(world),
        "note_blocks": sum(1 for b in world.values()
                           if b.startswith("minecraft:note_block")),
    }
    return world, entries, stats


def muted_notes(world: Dict[Coord, str]) -> List[Coord]:
    """返回**上方有方块**的音符盒坐标（会被闷音，必须为空）。"""
    bad = []
    for (x, y, z), block in world.items():
        if not block.startswith("minecraft:note_block"):
            continue
        if (x, y + 1, z) in world:
            bad.append((x, y, z))
    return bad


def bounds(world: Dict[Coord, str]) -> Tuple[int, int, int]:
    if not world:
        return (0, 0, 0)
    xs = [p[0] for p in world]
    ys = [p[1] for p in world]
    zs = [p[2] for p in world]
    return (max(xs) - min(xs) + 1, max(ys) - min(ys) + 1, max(zs) - min(zs) + 1)


def _dust(east="none", west="none", north="none", south="none") -> str:
    return (f"minecraft:redstone_wire[east={east},north={north},"
            f"power=0,south={south},west={west}]")


def build_layered_chained(song: Song,
                          ticks_per_layer: int = DEFAULT_TICKS_PER_LAYER,
                          per_tick: int = 3,
                          layer_height: int = DEFAULT_LAYER_HEIGHT,
                          lane_gap: int = DEFAULT_LANE_GAP,
                          max_ticks: int = 1200,
                          include_launch: bool = True
                          ) -> Tuple[Dict[Coord, str], List[Coord], dict]:
    """蛇形分层 + 垂直接力：层间用 3 格粉连接，**不需要调度器**。

    * 层方向交替（偶层 −X、奇层 +X），每层行尾正好在下一层行首下方；
    * 行尾音符被中继器强充能 → 旁边一格 `x∓2` 的粉得信号 → 上升 3 格 →
      下一层行首中继器的背面（粉 0 延迟，只多 2gt 的中继器，正好是一个 tick）；
    * 连接粉刻意放在 `x∓2`，避开音符盒正上方（`y+1`）以免闷音。

    层内仍是「中继器 + 3 音列」，与线性版逐 tick 一致。
    """
    ticks = min(max_ticks, max((n.tick for n in song.notes), default=0) + 1)
    lanes, _ = split_lanes(song.notes, ticks, per_tick)
    T = max(4, int(ticks_per_layer))
    layers = (ticks + T - 1) // T
    world: Dict[Coord, str] = {}
    entries: List[Coord] = []
    for lane_index, lane in enumerate(lanes):
        z0 = lane_index * lane_gap
        for layer in range(layers):
            y = layer * layer_height
            start = layer * T
            count = min(T, ticks - start)
            if count <= 0:
                continue
            l2r = layer % 2 == 1
            sign = 1 if l2r else -1
            for j in range(count):
                tick = start + j
                x = -2 * (count - 1 - j) if l2r else -2 * j
                nx = x + sign
                world[(x, y, z0)] = (
                    "minecraft:repeater[delay=1,facing=%s,locked=false,"
                    "powered=false]" % ("west" if l2r else "east"))
                world[(x, y - 1, z0)] = SUPPORT
                tones = lane.get(tick)
                if tones:
                    world.update(note_column(nx, y, z0, tones))
                else:
                    world[(nx, y, z0)] = SUPPORT
            head_x = -2 * (count - 1) if l2r else 0
            entries.append((head_x - 1 if l2r else 1, y, z0))
            if layer == 0 and include_launch:
                bx = head_x - 1 if l2r else 1
                world[(bx, y, z0)] = (
                    "minecraft:stone_button[face=floor,facing=west,"
                    "powered=false]")
                world[(bx, y - 1, z0)] = SUPPORT
            if layer + 1 < layers:
                # 转向位：层尾之后再补一级中继器（读层尾音符列），
                # 输出到粉——粉才是可靠的层间信号源。
                x_turn = 2 if l2r else -2 * count
                world[(x_turn, y, z0)] = (
                    "minecraft:repeater[delay=1,facing=%s,locked=false,"
                    "powered=false]" % ("west" if l2r else "east"))
                world[(x_turn, y - 1, z0)] = SUPPORT
                px = x_turn + sign
                world[(px, y, z0)] = _dust(
                    north="side", south="side",
                    east="side" if sign > 0 else "none",
                    west="none" if sign > 0 else "side")
                x_cursor = px
                for step in range(1, layer_height + 1):
                    x_cursor += sign
                    world[(x_cursor, y + step - 1, z0)] = SUPPORT
                    world[(x_cursor, y + step, z0)] = _dust(
                        north="side", south="side")
                # 换轨到 z0+2：中间隔着一格，粉不能隔格连接，必须用中继器。
                # y+layer_height 层的 z0+1 是空的（lane 内音符只在 y 层），
                # 所以跨 z 不会与音符列冲突。
                track_z = z0 + 2
                top_y = y + layer_height
                world[(x_cursor, top_y, z0 + 1)] = (
                    "minecraft:repeater[delay=1,facing=north,locked=false,"
                    "powered=false]")
                world[(x_cursor, top_y, track_z)] = _dust(
                    north="side", south="side")
                next_is_odd = (layer + 1) % 2 == 1
                target = (-2 * (count - 1) - 1) if next_is_odd else 1
                while x_cursor != target:
                    x_cursor -= sign
                    world[(x_cursor, top_y, track_z)] = _dust(
                        north="side", south="side")
                # 回到 z0 的输入格，同样用中继器跨 z
                world[(target, top_y, z0 + 1)] = (
                    "minecraft:repeater[delay=1,facing=south,locked=false,"
                    "powered=false]")
                world[(target, top_y, z0)] = _dust(
                    east="side" if sign < 0 else "none",
                    west="none" if sign < 0 else "side",
                    north="side", south="side")
    # 关键：红石粉下方必须有实心方块，否则粘贴时会掉落成空气
    # （probe 实测：层间连接粉全变成 AIR，是接力失败的根因之一）。
    for (x, y, z) in list(world):
        block = world[(x, y, z)]
        # 粉和中继器都需要下方有实心方块，否则粘贴后会掉落成空气
        needs_support = ("redstone_wire" in block or "repeater" in block
                         or "comparator" in block)
        if needs_support and (x, y - 1, z) not in world:
            world[(x, y - 1, z)] = SUPPORT
    stats = {"ticks": ticks, "ticks_per_layer": T, "layers": layers,
             "lanes": len(lanes), "layer_height": layer_height,
             "blocks": len(world),
             "note_blocks": sum(1 for b in world.values()
                                if b.startswith("minecraft:note_block")),
             "entries": [list(p) for p in entries]}
    return world, entries, stats
