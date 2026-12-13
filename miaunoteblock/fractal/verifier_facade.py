"""生成器与验证器之间的薄适配层。

生成器只产世界字典，验证器只读世界；这里把「找启动点 + 跑模拟 + 比对
音符多重集」串起来，避免 CLI 直接依赖验证器内部结构。
"""

from __future__ import annotations

import collections
from typing import Dict, List, Optional, Tuple

from simulators.redstone_sim import FACING_VECTORS, Simulator, classify_world


def layer_launch(world: Dict[Tuple[int, int, int], dict], lines: int) -> List:
    """每条播放线最西中继器的 back，作为启动红石块位置。"""
    buckets = collections.defaultdict(list)
    for position, block in world.items():
        if block["id"] != "repeater":
            continue
        buckets[(position[1] - 1) // 4].append(position)
    launch = []
    for poses in buckets.values():
        min_x = min(pos[0] for pos in poses)
        for pos in poses:
            if pos[0] != min_x:
                continue
            facing = FACING_VECTORS.get(
                world[pos]["props"].get("facing", "north"), (0, 0, 1))
            # 输出方向 = -facing，输入端在 +facing
            launch.append((pos[0] + facing[0], pos[1] + facing[1],
                           pos[2] + facing[2]))
    return launch


def simulate(world: Dict[Tuple[int, int, int], dict], launch: List, song,
             max_ticks: int = 20000, song_limit: Optional[int] = None,
             note_events: Optional[List] = None) -> dict:
    parts = classify_world(world)
    sim = Simulator(world, parts=parts)
    result = sim.run(list(launch), max_ticks=max_ticks)
    # 模拟窗口是 game tick；按「窗口结束前已发声」过滤预期音符，
    # 避免把窗口边界后的音符误报成多音。
    window_limit = max_ticks // 2 - 4
    limit = song.redstone_ticks if song_limit is None else song_limit
    limit = min(limit, window_limit)
    expected = collections.Counter(
        (note.instrument, (note.key - 33) % 25)
        for note in song.notes if note.tick <= limit)
    # 只比对模拟窗口内的事件，窗口边界之后的音符不计入
    deadline = 2 * limit + 4
    actual = collections.Counter(
        (event["instrument"], event["pitch"]) for event in result["events"]
        if event["game_tick"] <= deadline)
    missing = expected - actual
    extra = actual - expected
    precise = None
    if note_events:
        limit = min(limit, (max_ticks - 8) // 2)
        expected_pos = {}
        for _gid, _vid, tick, x, y, z in note_events:
            if tick <= limit:
                expected_pos[(x, y, z)] = tick
        actual_pos = {}
        # 只统计窗口内的事件；窗口边界后的音符不属于本次比对
        deadline = 2 * limit + 2
        for event in result["events"]:
            if event["game_tick"] <= deadline:
                actual_pos.setdefault(event["pos"], []).append(event["game_tick"])
        missing_pos = [pos for pos in expected_pos if pos not in actual_pos]
        extra_pos = [pos for pos in actual_pos if pos not in expected_pos]
        deltas = []
        for pos, tick in expected_pos.items():
            if pos in actual_pos:
                deltas.append(actual_pos[pos][0] - 2 * tick)
        base = collections.Counter(deltas).most_common(1)
        offset = base[0][0] if base else 0
        skew = collections.Counter(delta - offset for delta in deltas)
        precise = {
            "missing_pos": len(missing_pos),
            "extra_pos": len(extra_pos),
            "offset": offset,
            "skew_max": max((abs(k) for k in skew), default=0),
            "skew_counts": {int(k): v for k, v in sorted(skew.items())},
        }

    return {
        "precise": precise,
        "ticks": max_ticks,
        "events": len(result["events"]),
        "planned": sum(expected.values()),
        "missing": sum(missing.values()),
        "extra": sum(extra.values()),
        "multiset_ok": expected == actual,
        "powered_repeaters": len(result["powered_repeaters"]),
        "repeaters": len(parts["repeaters"]),
    }
