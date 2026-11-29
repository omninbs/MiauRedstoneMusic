"""计划（plan）与模拟结果（simulation）的逐 tick 比对与文本报告。"""

import bisect
from collections import defaultdict
from typing import Dict, List, Tuple

from ..volume import LISTENER_EYE, distance_3d, volume_from_distance
from .common import Coord


def _note_key(note) -> int:
    return note.key if hasattr(note, "key") else note.pitch


def _note_pitch(note) -> int:
    """与 generation.note_to_pitch 等价，但避免导入生成器（连带 mcschematic）。

    验证器应当独立于生成器，这一点也让命令行启动更快。
    """
    return (_note_key(note) - 33) % 25

def _center(position: Coord) -> Tuple[float, float, float]:
    """音符盒的发声位置 = 方块中心（三个轴都取 +0.5）。

    Java 版的 note block 声源就是方块中心，而不是上表面或方块起点；
    玩家（Listener）位于走廊方块中心 ``base_z + 0.5``，所以左右两侧的
    横向距离严格对称。
    """
    return (position[0] + 0.5, position[1] + 0.5, position[2] + 0.5)



def compare(plan: dict, simulation: dict, sound_range: float = 48.0,
            tick_offset: Optional[int] = None) -> dict:
    """把模拟结果换算成歌曲 tick 并和 plan 里的音符逐 tick 比对。"""
    player = simulation.get("player")
    track = simulation.get("player_track") or []
    track.sort(key=lambda item: item["game_tick"])

    if tick_offset is None:
        first_events = simulation.get("events") or []
        first_ticks = [entry["tick"] for entry in plan.get("notes", [])]
        if first_events and first_ticks:
            tick_offset = first_events[0]["game_tick"] - 2 * min(first_ticks)
        else:
            tick_offset = 0

    # 玩家轨迹预处理成两个数组，用二分查找取代逐事件线性扫描
    # （旧写法在几万事件 × 几千个 tp 命令方块时是 O(n²)，占了比对的大头）。
    track_ticks = [entry["game_tick"] for entry in track]
    track_positions = [entry["pos"] for entry in track]
    fallback_player = simulation.get("initial_player") or player

    def player_at(game_tick: int):
        index = bisect.bisect_right(track_ticks, game_tick) - 1
        if index >= 0:
            return track_positions[index]
        return fallback_player

    events = []
    for event in simulation["events"]:
        song_tick = (event["game_tick"] - tick_offset) // 2
        center = _center(event["pos"])
        listener = player_at(event["game_tick"])
        distance = None
        volume = None
        side = 0
        if listener is not None:
            # 听者在耳朵高度，而不是脚底
            distance = distance_3d(center[0], center[1], center[2],
                                   listener[0], listener[1] + LISTENER_EYE, listener[2])
            volume = volume_from_distance(distance, sound_range)
            side = 1 if center[2] > listener[2] else (-1 if center[2] < listener[2] else 0)
        events.append({
            **event,
            "song_tick": song_tick,
            "distance": distance,
            "volume": volume,
            "side": side,
        })

    planned = defaultdict(list)
    for entry in plan.get("notes", []):
        planned[entry["tick"]].append({
            "pitch": _note_pitch(entry["note"]),
            "instrument": entry["note"].instrument,
            "side": entry.get("side", 0),
            "volume_plan": entry.get("volume_plan"),
            "volume_nbs": entry.get("volume_nbs"),
            "volume_original": entry.get("volume_original"),
            "pos": entry.get("pos"),
        })

    simulated = defaultdict(list)
    for event in events:
        simulated[event["song_tick"]].append(event)

    missing = []
    extra = []
    volume_errors = []
    stray_events = 0
    stray_ticks = set()
    timbre_mismatch = 0
    pitch_mismatch = 0
    max_tick = max(list(planned.keys()) + list(simulated.keys()), default=0)
    for tick in range(0, max_tick + 1):
        expected = sorted((item["instrument"], item["pitch"]) for item in planned.get(tick, []))
        actual = sorted((item["instrument"], item["pitch"]) for item in simulated.get(tick, []))
        if expected != actual:
            if len(actual) < len(expected):
                missing.append(tick)
            elif len(actual) > len(expected):
                extra.append(tick)
            else:
                missing.append(tick)
            # 逐项判断是「音色错」还是「音高错」：两者都是生成/解析错误，
            # 但定位问题时要区分（音色由音符盒下方方块决定，音高由 note= 决定）
            expected_timbres = defaultdict(int)
            actual_timbres = defaultdict(int)
            expected_pitches = defaultdict(int)
            actual_pitches = defaultdict(int)
            for instrument, pitch in expected:
                expected_timbres[instrument] += 1
                expected_pitches[pitch] += 1
            for instrument, pitch in actual:
                actual_timbres[instrument] += 1
                actual_pitches[pitch] += 1
            if expected_timbres != actual_timbres:
                timbre_mismatch += 1
            if expected_pitches != actual_pitches:
                pitch_mismatch += 1
        # 音量误差：先按「音色 + 音高 + 方块位置」配对；
        # 对不上位置的音就是串线导致的误触发。
        pool = list(planned.get(tick, []))
        for event in simulated.get(tick, []):
            chosen = None
            for candidate in pool:
                if (candidate["instrument"], candidate["pitch"]) != (
                        event["instrument"], event["pitch"]):
                    continue
                if candidate.get("pos") is None or candidate["pos"] == event["pos"]:
                    chosen = candidate
                    break
            if chosen is None:
                stray_events += 1
                stray_ticks.add(tick)
                continue
            if event["volume"] is not None and chosen.get("volume_plan") is not None:
                volume_errors.append(abs(event["volume"] - chosen["volume_plan"]))
            pool.remove(chosen)

    # 实际"听到"的音量：同一 tick、同音高、同音色的左右音符盒会叠加
    heard_sim: Dict[Tuple[int, int, int], float] = defaultdict(float)
    for event in events:
        if event["volume"] is not None:
            heard_sim[(event["song_tick"], event["instrument"], event["pitch"])] += event["volume"]
    heard_plan: Dict[Tuple[int, int, int], float] = defaultdict(float)
    for tick, items in planned.items():
        for item in items:
            if item.get("side", 0) < 0:
                continue          # 左右成对的音符只计一次，避免重复累加
            heard_plan[(tick, item["instrument"], item["pitch"])] += item.get("volume_nbs") or 0.0
    heard_errors = [abs(heard_sim.get(key, 0.0) - value) for key, value in heard_plan.items()]

    # 为了满足红石线 15 格限制而被改写的音量（相当于直接修改曲谱目标）。
    # 只统计一侧，避免左右镜像重复计数。
    volume_shifts = [
        abs(item["volume_nbs"] - item["volume_original"])
        for items in planned.values() for item in items
        if item.get("volume_original") is not None and item.get("side", 0) >= 0
    ]

    matched = sum(1 for tick in range(0, max_tick + 1)
                  if sorted((i["instrument"], i["pitch"]) for i in planned.get(tick, []))
                  == sorted((i["instrument"], i["pitch"]) for i in simulated.get(tick, [])))
    stats = {
        "ticks": max_tick + 1,
        "matched_ticks": matched,
        "missing_ticks": missing,
        "extra_ticks": extra,
        "note_events": len(events),
        "planned_notes": sum(len(v) for v in planned.values()),
        "volume_mean_error": (sum(volume_errors) / len(volume_errors)) if volume_errors else 0.0,
        "volume_max_error": max(volume_errors) if volume_errors else 0.0,
        "heard_mean_error": (sum(heard_errors) / len(heard_errors)) if heard_errors else 0.0,
        "heard_max_error": max(heard_errors) if heard_errors else 0.0,
        "left_notes": sum(1 for event in events if event["side"] < 0),
        "right_notes": sum(1 for event in events if event["side"] > 0),
        "stray_events": stray_events,
        "stray_ticks": sorted(stray_ticks),
        "timbre_mismatch_ticks": timbre_mismatch,
        "pitch_mismatch_ticks": pitch_mismatch,
        "volume_shifted_notes": sum(1 for value in volume_shifts if value > 0.06),
        "volume_shift_max": max(volume_shifts) if volume_shifts else 0.0,
    }
    stats["crossing_free"] = stray_events == 0
    stats["timbre_ok"] = timbre_mismatch == 0
    stats["pitch_ok"] = pitch_mismatch == 0
    stats["passed"] = not missing and not extra
    return {"events": events, "planned": planned, "simulated": simulated, "stats": stats}



def format_report(result: dict) -> str:
    stats = result["stats"]
    lines = [
        f"  歌曲 tick 数      : {stats['ticks']}",
        f"  逐 tick 完全一致  : {stats['matched_ticks']}/{stats['ticks']}",
        f"  模拟音符事件      : {stats['note_events']}（计划 {stats['planned_notes']}）",
        f"  左右声道音符      : 左 {stats['left_notes']} / 右 {stats['right_notes']}",
        f"  音量误差(单盒)    : 平均 {stats['volume_mean_error']:.4f}，最大 {stats['volume_max_error']:.4f}",
        f"  音量误差(左右叠加): 平均 {stats['heard_mean_error']:.4f}，最大 {stats['heard_max_error']:.4f}",
    ]
    crossing_text = ("无" if stats.get("stray_events", 0) == 0
                     else f"{stats['stray_events']} 个音符落在非计划位置（串线）")
    lines.append(f"  串线 / 误触发      : {crossing_text}")
    timbre_text = ("一致" if stats.get("timbre_ok") else
                   f"{stats['timbre_mismatch_ticks']} 个 tick 音色不符")
    lines.append(f"  音色复核          : {timbre_text}")
    pitch_text = ("一致" if stats.get("pitch_ok") else
                  f"{stats['pitch_mismatch_ticks']} 个 tick 音高不符")
    lines.append(f"  音高复核          : {pitch_text}")
    if stats.get("volume_shifted_notes"):
        lines.append(
            f"  音量平滑          : {stats['volume_shifted_notes']} 个音符为满足 15 格线路限制"
            f"调整了音量（最大 {stats['volume_shift_max'] * 100:.1f}%）")
    if stats.get("stray_ticks"):
        lines.append(f"  串线所在 tick     : {stats['stray_ticks'][:10]}")
    if stats["missing_ticks"]:
        lines.append(f"  有缺失的 tick     : {stats['missing_ticks'][:10]}")
    if stats["extra_ticks"]:
        lines.append(f"  有多余的 tick     : {stats['extra_ticks'][:10]}")
    lines.append(f"  结论              : {'通过' if stats['passed'] else '未通过'}")
    return "\n".join(lines)
