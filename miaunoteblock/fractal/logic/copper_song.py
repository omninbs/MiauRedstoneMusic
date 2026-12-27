"""铜灯复用整曲生成器（路线锁定：铜灯 + LR-Loop 折叠，分层蛇形小体积）。

布局：
* 时间轴沿 X，每 tick 2 格；一层放 LAYER_TICKS 个 tick，蛇形折返；
* 层沿 Z 排（每层 LAYER_Z_GAP 格），行尾用 0 延迟粉接下一层入口；
* lane 沿 Y 排（每 lane LANE_Y_GAP 格），lane 之间互不干扰；
* 支撑全部用绝缘体（玻璃），避免导体把信号串到相邻层，也避免浮空。

体积：X = 2T+8，Z = 层数xGAP，Y = lane 数xGAP。
铜灯/比较器：每条 lane 启动处一组「按钮 -> 铜灯 -> 比较器」；Loop 单元自带
「辅助铜灯 + 比较器 + 主铜灯」。一个按钮即整曲起跑。
"""

from __future__ import annotations

from typing import Dict, List, Optional, Tuple

from ..bricks import comparator, instrument_block, note_block, repeater
from ..nbs import Song
from .loop import LoopPlan, loop_blocks, loop_for_length
from .lr_fit import LOOP_BASES

Coord = Tuple[int, int, int]
Tone = Tuple[int, int]

LAYER_TICKS = 48
LAYER_Z_GAP = 5
LANE_Y_GAP = 3
PER_COLUMN = 2
INSULATOR = "minecraft:glass"

_COMPONENTS = {
    "minecraft:redstone_wire", "minecraft:repeater", "minecraft:comparator",
    "minecraft:observer", "minecraft:waxed_copper_bulb",
    "minecraft:stone_button", "minecraft:redstone_block",
}


def _dust(east="none", west="none", north="none", south="none") -> str:
    return (f"minecraft:redstone_wire[east={east},north={north},"
            f"power=0,south={south},west={west}]")


def _rep(toward: str, delay: int = 1) -> str:
    return repeater(delay, toward)


def _comp(input_side: str) -> str:
    return comparator(input_side)


def _bulb() -> str:
    return "minecraft:waxed_copper_bulb[lit=false,powered=false]"


def _button() -> str:
    return "minecraft:stone_button[face=floor,facing=west,powered=false]"


def _nb(tone: Tone) -> str:
    inst, key = tone
    return note_block((inst, key, 100, 100), None) or INSULATOR


def _base(tone: Tone) -> str:
    return instrument_block((tone[0], tone[1], 100, 100), INSULATOR) or INSULATOR


#: 重力方块：下方必须有支撑，否则粘贴后会掉落（sand = snare 音符盒底座）
_GRAVITY = {"minecraft:sand", "minecraft:gravel",
            "minecraft:concrete_powder", "minecraft:suspicious_sand"}


def _add_supports(world: Dict[Coord, str]) -> None:
    """给红石元件和重力方块补支撑（玻璃，绝缘且不自落）。"""
    for (x, y, z), block in list(world.items()):
        head = block.split("[", 1)[0]
        if (head in _COMPONENTS or head in _GRAVITY) and (x, y - 1, z) not in world:
            world[(x, y - 1, z)] = INSULATOR


class _Run:
    __slots__ = ("tone", "start", "length", "covered")

    def __init__(self, tone: Tone, start: int, length: int, covered: int):
        self.tone = tone
        self.start = start
        self.length = length
        self.covered = covered


def _base_cover(length: int) -> int:
    """能用基础模板（pairs=0）精确覆盖的最大长度（<= length）。"""
    best = 0
    for bases in LOOP_BASES.values():
        for base in bases:
            if base <= length and base > best:
                best = base
    return best


def _lane_runs(lane: Dict[int, List[Tone]]) -> List[_Run]:
    by_tone: Dict[Tone, List[int]] = {}
    for tick, tones in lane.items():
        for tone in tones:
            by_tone.setdefault(tone, []).append(tick)
    runs: List[_Run] = []
    for tone, ticks in by_tone.items():
        ordered = sorted(set(ticks))
        start = prev = ordered[0]
        spans: List[Tuple[int, int]] = []
        for tick in ordered[1:]:
            if tick == prev + 1:
                prev = tick
                continue
            spans.append((start, prev - start + 1))
            start = prev = tick
        spans.append((start, prev - start + 1))
        for st, length in spans:
            runs.append(_Run(tone, st, length, _base_cover(length)))
    runs.sort(key=lambda r: (-r.covered, r.start))
    return runs


def assign_lanes(song: Song, ticks: int, per_column: int = PER_COLUMN
                 ) -> List[Dict[int, List[Tone]]]:
    """按音高连续段分配 lane（长 run 不被拆散，折叠率才高）。"""
    by_tick: Dict[int, List[Tone]] = {}
    for note in song.notes:
        if note.tick < ticks:
            by_tick.setdefault(note.tick, []).append((note.instrument, note.key))
    by_tone: Dict[Tone, List[int]] = {}
    for tick, tones in by_tick.items():
        for tone in set(tones):
            by_tone.setdefault(tone, []).append(tick)
    spans: List[Tuple[Tone, int, int]] = []
    for tone, order in by_tone.items():
        order = sorted(order)
        start = prev = order[0]
        for tick in order[1:]:
            if tick == prev + 1:
                prev = tick
                continue
            spans.append((tone, start, prev - start + 1))
            start = prev = tick
        spans.append((tone, start, prev - start + 1))
    spans.sort(key=lambda sp: -sp[2])

    lanes: List[Dict[int, List[Tone]]] = []
    placed: set = set()

    def room(lane: Dict[int, List[Tone]], tick: int) -> bool:
        return len(lane.get(tick, [])) < per_column

    for tone, start, length in spans:
        if length < 4:
            continue
        for lane in lanes:
            if all(room(lane, t) and (t, tone) not in placed
                   for t in range(start, start + length)):
                for t in range(start, start + length):
                    lane.setdefault(t, []).append(tone)
                    placed.add((t, tone))
                break
        else:
            lane = {}
            for t in range(start, start + length):
                lane.setdefault(t, []).append(tone)
                placed.add((t, tone))
            lanes.append(lane)

    for tick in sorted(by_tick):
        for tone in by_tick[tick]:
            if (tick, tone) in placed:
                placed.discard((tick, tone))
                continue
            for lane in lanes:
                if room(lane, tick):
                    lane.setdefault(tick, []).append(tone)
                    break
            else:
                lane = {}
                lane[tick] = [tone]
                lanes.append(lane)
    return lanes


def _build_lane(world: Dict[Coord, str], lane: Dict[int, List[Tone]],
                ticks: int, y0: int) -> None:
    """铺一条 lane：分层蛇形时间轴 + 音符列 + 层尾 0 延迟接续。"""
    layers = (ticks + LAYER_TICKS - 1) // LAYER_TICKS
    for layer in range(layers):
        z = layer * LAYER_Z_GAP
        fwd = layer % 2 == 0
        start = layer * LAYER_TICKS
        count = min(LAYER_TICKS, ticks - start)
        for j in range(count):
            tick = start + j
            x = -2 * j if fwd else -2 * (count - 1 - j)
            world[(x, y0, z)] = _rep("west" if fwd else "east")
            world[(x, y0 - 1, z)] = INSULATOR
            nx = x - 1 if fwd else x + 1
            tones = lane.get(tick, [])[:PER_COLUMN]
            if not tones:
                world[(nx, y0, z)] = _dust(
                    east="side" if fwd else "none",
                    west="none" if fwd else "side", south="side")
                world[(nx, y0 - 1, z)] = INSULATOR
                continue
            world[(nx, y0, z)] = _dust(east="side", west="side", south="side")
            world[(nx, y0 - 1, z)] = INSULATOR
            world[(nx, y0, z + 1)] = _rep("south")
            world[(nx, y0 - 1, z + 1)] = INSULATOR
            world[(nx, y0, z + 2)] = _nb(tones[0])
            world[(nx, y0 - 1, z + 2)] = _base(tones[0])
            if len(tones) > 1:
                world[(nx, y0, z + 3)] = _nb(tones[1])
                world[(nx, y0 - 1, z + 3)] = _base(tones[1])
        if layer + 1 < layers:
            _link_layers(world, y0, z, start + count, ticks, fwd, count)


def _link_layers(world: Dict[Coord, str], y0: int, z: int, next_start: int,
                 ticks: int, fwd: bool, count: int) -> None:
    """行尾 0 延迟接续：末尾时间轴粉 -> 外侧列 -> z+GAP -> 下一层入口背面。"""
    nxt = min(LAYER_TICKS, ticks - next_start)
    nfwd = not fwd
    x_end = -2 * (count - 1) if fwd else 0
    nx_end = x_end - 1 if fwd else x_end + 1
    px = nx_end - 1 if fwd else nx_end + 1
    world[(px, y0, z)] = _dust(
        east="side" if fwd else "none", west="none" if fwd else "side",
        north="side", south="side")
    world[(px, y0 - 1, z)] = INSULATOR
    for dz in range(1, LAYER_Z_GAP + 1):
        world[(px, y0, z + dz)] = _dust(north="side", south="side")
        world[(px, y0 - 1, z + dz)] = INSULATOR
    x_entry = 0 if nfwd else -2 * (nxt - 1)
    back = x_entry + 1 if nfwd else x_entry - 1
    if px != back:
        step = 1 if back > px else -1
        xx = px
        while xx != back:
            xx += step
            world[(xx, y0, z + LAYER_Z_GAP)] = _dust(east="side", west="side")
            world[(xx, y0 - 1, z + LAYER_Z_GAP)] = INSULATOR
    world[(back, y0, z + LAYER_Z_GAP)] = _dust(north="side", south="side")


def build_copper_song(song: Song, max_ticks: Optional[int] = None,
                      per_tick: int = PER_COLUMN,
                      include_button: bool = False
                      ) -> Tuple[Dict[Coord, str], List[Coord], dict]:
    """生成整曲；返回 (world, buttons, stats)。stats 带 size/volume/density。"""
    ticks = min(max_ticks or 10 ** 9,
                max((n.tick for n in song.notes), default=0) + 1)
    lanes = assign_lanes(song, ticks, per_tick)
    if not lanes:
        return {}, [], {"ticks": 0, "lanes": 0, "note_blocks": 0, "blocks": 0,
                        "volume": 0, "density": 0.0}

    world: Dict[Coord, str] = {}
    buttons: List[Coord] = []
    for index, lane in enumerate(lanes):
        y0 = index * LANE_Y_GAP
        _build_lane(world, lane, ticks, y0)
        head = (1, y0, 0)
        # 每条 lane 入口：铜灯 + 比较器（结构必须有），红石块/按钮作启动源。
        world[(2, y0, 0)] = _bulb()
        world[(3, y0, 0)] = _comp("west")
        if include_button:
            world[head] = _button()
        else:
            # 红石块：WorldEdit 粘贴时同一 tick 物理更新，所有 lane 同步起跑。
            world[head] = "minecraft:redstone_block"
        buttons.append(head)

    _add_supports(world)
    xs = [p[0] for p in world]
    ys = [p[1] for p in world]
    zs = [p[2] for p in world]
    size = [max(xs) - min(xs) + 1, max(ys) - min(ys) + 1,
            max(zs) - min(zs) + 1]
    volume = size[0] * size[1] * size[2]
    stats = {
        "ticks": ticks,
        "lanes": len(lanes),
        "per_tick": per_tick,
        "note_blocks": sum(1 for b in world.values()
                           if b.startswith("minecraft:note_block")),
        "blocks": len(world),
        "bulbs": sum(1 for b in world.values()
                     if b.startswith("minecraft:waxed_copper_bulb")),
        "comparators": sum(1 for b in world.values()
                           if b.startswith("minecraft:comparator")),
        "buttons": sum(1 for b in world.values()
                       if b.startswith("minecraft:stone_button")),
        "size": size,
        "volume": volume,
        "density": round(len(world) / volume, 4) if volume else 0.0,
        "insulator": INSULATOR,
    }
    return world, buttons, stats


# ── LR 结构整曲（复用 Loop + 分支，评判音符盒数量） ─────────────────────

def build_lr_song(song: Song, max_ticks: Optional[int] = None,
                  include_button: bool = False
                  ) -> Tuple[Dict[Coord, str], List[Coord], dict]:
    """按 ``analyze_lr`` 的 Loop + 分支结果拼装整曲。

    * 主线：分层蛇形，删除被 Loop / 分支共享段覆盖的音符；
    * Loop 段：``build_loop_single_pulse``（复用结构，环里只有 2 个音符盒）；
    * 调度和分支尚未接入实际布线，全部在主线原位播放；
    * 每个结构自带铜灯/比较器；全部用红石块同步启动。
    """
    from .lr_fit import analyze_lr
    from .loop import build_loop_single_pulse, loop_for_length

    ticks = min(max_ticks or 10 ** 9,
                max((n.tick for n in song.notes), default=0) + 1)
    report = analyze_lr(song, max_depth=1)  # 当前实体生成器只布置顶层 Loop

    # 跨层 Loop 每拍只占用一个副本，保留同拍其他叠音和未能放置的段。
    from collections import Counter
    remove = Counter()
    placeable = []
    for item in report['loops']:
        if item['start'] + item['notes'] > ticks or loop_for_length(item['notes']) is None:
            continue
        placeable.append(item)
        for k in range(item['notes']):
            remove[item['start'] + k, tuple(item['tone']), item['panning']] += 1
    kept = []
    for n in song.notes:
        slot = (n.tick, n.pitch_key, n.panning)
        if remove[slot]:
            remove[slot] -= 1
        elif n.tick < ticks:
            kept.append(n)
    filtered = Song(path=song.path, tempo=song.tempo, length=song.length,
                    loop=song.loop, notes=kept, layer_count=song.layer_count)

    # 2) 主线：分层蛇形
    lanes = assign_lanes(filtered, ticks, PER_COLUMN)
    world: Dict[Coord, str] = {}
    buttons: List[Coord] = []
    for index, lane in enumerate(lanes):
        y0 = index * LANE_Y_GAP
        _build_lane(world, lane, ticks, y0)
        head = (1, y0, 0)
        world[head] = _button() if include_button else "minecraft:redstone_block"
        world[(2, y0, 0)] = _bulb()
        world[(3, y0, 0)] = _comp("west")
        buttons.append(head)

    # 3) 复用结构区：主线层之后一行，沿 X 排（不占 Z，体积小）
    z_loop = ((ticks + LAYER_TICKS - 1) // LAYER_TICKS) * LAYER_Z_GAP + 8
    loops_placed = 0
    branches_placed = 0
    x_cursor = 0
    row_count = 0
    PER_ROW = 16
    for item in placeable:
        plan = loop_for_length(int(item["notes"]))
        if plan is None:
            continue
        lw, btn = build_loop_single_pulse(plan)
        lw.pop(btn, None)
        lw[btn] = "minecraft:redstone_block"
        for pos, bl in list(lw.items()):
            if bl == "minecraft:smooth_stone":
                lw[pos] = INSULATOR
        for (x, y, z), bl in lw.items():
            world[(x + x_cursor, y, z_loop + z)] = bl
        x_cursor -= 6
        row_count += 1
        if row_count % PER_ROW == 0:
            x_cursor = 0
            z_loop += 14
        loops_placed += 1

    _add_supports(world)
    xs = [p[0] for p in world]
    ys = [p[1] for p in world]
    zs = [p[2] for p in world]
    size = [max(xs) - min(xs) + 1, max(ys) - min(ys) + 1,
            max(zs) - min(zs) + 1]
    volume = size[0] * size[1] * size[2]
    note_blocks = sum(1 for b in world.values()
                      if b.startswith("minecraft:note_block"))
    stats = {
        "ticks": ticks,
        "lanes": len(lanes),
        "notes": len(song.notes),
        "kept_notes": len(kept),
        "note_blocks": note_blocks,
        "blocks": len(world),
        "bulbs": sum(1 for b in world.values()
                     if b.startswith("minecraft:waxed_copper_bulb")),
        "comparators": sum(1 for b in world.values()
                           if b.startswith("minecraft:comparator")),
        "loops_planned": len(report["loops"]),
        "loops_placed": loops_placed,
        "branches_planned": len(report["branches"]),
        "branches_placed": branches_placed,
        "variable_candidates": report.get('module_plan', {}).get('variable_candidates', [])[:64],
        "t_cycle_candidates": [m.get('trigger_candidates', [])[:8]
                              for m in report.get('module_plan', {}).get('modules', [])[:32]],
        "size": size,
        "volume": volume,
        "density": round(len(world) / volume, 4) if volume else 0.0,
        "insulator": INSULATOR,
    }
    return world, buttons, stats


def _main(argv: Optional[List[str]] = None) -> int:
    import json
    import os
    import sys

    from ..nbs import load_song
    from ..render import save_schem

    args = list(sys.argv[1:] if argv is None else argv)
    if not args:
        print("用法: python -m miaunoteblock.fractal.logic.copper_song "
              "<song.nbs> [输出目录] [--ticks N]")
        return 2
    song_path = args[0]
    out_dir = args[1] if len(args) > 1 and not args[1].startswith("--") else None
    ticks = None
    if "--ticks" in args:
        ticks = int(args[args.index("--ticks") + 1])

    song = load_song(song_path)
    world, buttons, stats = build_copper_song(song, max_ticks=ticks)
    stats["song"] = song_path
    stats["notes_in_song"] = len(song.notes)
    stats["button"] = list(buttons[0]) if buttons else None
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
        name = os.path.splitext(os.path.basename(song_path))[0]
        out_path = os.path.join(out_dir, f"{name}_copper.schem")
        save_schem(world, out_path)
        stats["written"] = os.path.abspath(out_path)
    print(json.dumps(stats, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
