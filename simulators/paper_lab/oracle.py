"""NBS 预言机：把 ``.nbs`` 展开成“每个游戏 tick 应该响哪些音符”。

NBS 的 tick 与游戏 tick 的关系由生成器决定：``miaunoteblock`` 的链式布局
里每个事件占 2 格（1 格事件 + 1 格 delay=1 中继器），即
**1 NBS tick = 2 game tick**（``TICKS_PER_NBS_TICK``）。

对齐规则（用户指定）：**以实际回放的第一个音符为基准**，把 NBS 的第一个
音符平移到同一 tick，之后所有期望音符按同一偏移平移。这样结构前摇、
启动红石块的注入延迟都不会被误判成错位。
"""

from collections import Counter
from typing import Dict, List, Optional, Tuple

try:  # 项目自己的读取器能处理中文歌名；pynbs 用 cp1252 会崩
    from miaunoteblock.fractal.nbs import load_song as _load_song
except Exception:  # pragma: no cover
    _load_song = None

# 1 NBS tick 对应的游戏 tick 数（与 miaunoteblock 的 2 格/事件一致）
TICKS_PER_NBS_TICK = 2

# Paper/Bukkit Instrument 名称 → NBS 乐器 id（与 redstone_sim.common 一致）
PAPER_INSTRUMENT_IDS = {
    "PIANO": 0,
    "BASS_GUITAR": 1,
    "BASS_DRUM": 2,
    "SNARE_DRUM": 3,
    "STICKS": 4,
    "GUITAR": 5,
    "FLUTE": 6,
    "BELL": 7,
    "CHIME": 8,
    "XYLOPHONE": 9,
    "IRON_XYLOPHONE": 10,
    "COW_BELL": 11,
    "DIDGERIDOO": 12,
    "BIT": 13,
    "BANJO": 14,
    "PLING": 15,
}


def note_pitch(key: int) -> int:
    """NBS 的 MIDI key → 音符盒 0–24 音高（与生成器保持一致）。"""
    return (key - 33) % 25


def load_expected(path: str,
                  ticks_per_nbs_tick: int = TICKS_PER_NBS_TICK) -> List[dict]:
    """读取 NBS，返回按游戏 tick 排序的期望音符。"""
    if _load_song is not None:
        song = _load_song(path)
        events = []
        for note in song.notes:
            events.append({
                "tick": int(note.tick) * ticks_per_nbs_tick,
                "nbs_instrument": int(note.instrument),
                "pitch": note_pitch(int(note.key)),
            })
        events.sort(key=lambda event: event["tick"])
        return events
    import pynbs
    song = pynbs.read(path)
    events = []
    for note in song.notes:
        events.append({
            "tick": int(note.tick) * ticks_per_nbs_tick,
            "nbs_instrument": int(note.instrument),
            "pitch": note_pitch(int(note.key)),
        })
    events.sort(key=lambda event: event["tick"])
    return events


def actual_events(notes: List[dict]) -> List[dict]:
    """把插件导出的原始音符转成与期望一致的形状。"""
    events = []
    for note in notes:
        instrument = PAPER_INSTRUMENT_IDS.get(
            str(note.get("instrument", "")).upper())
        if instrument is None:
            continue
        events.append({
            "tick": int(note["tick"]),
            "nbs_instrument": instrument,
            "pitch": int(note["note"]),
            "pos": note.get("pos"),
        })
    events.sort(key=lambda event: event["tick"])
    return events


def align(actual: List[dict], expected: List[dict]) -> Tuple[Optional[int], str]:
    """返回 ``(offset, 说明)``；offset 是加到期望 tick 上的值。"""
    if not actual:
        return None, "服务端没有采集到任何音符"
    if not expected:
        return None, "NBS 里没有音符"
    return actual[0]["tick"] - expected[0]["tick"], ""


def compare(actual: List[dict], expected: List[dict],
            offset: int) -> dict:
    """按（游戏 tick, 乐器, 音高）多重集比对。

    位置不参与比对：同一首歌可以有多种合法布局。返回缺失/多余/音高
    不符的明细与总体一致率。
    """
    expected_by_tick: Dict[int, Counter] = {}
    for event in expected:
        tick = event["tick"] + offset
        expected_by_tick.setdefault(tick, Counter())[
            (event["nbs_instrument"], event["pitch"])] += 1
    actual_by_tick: Dict[int, Counter] = {}
    for event in actual:
        tick = event["tick"]
        actual_by_tick.setdefault(tick, Counter())[
            (event["nbs_instrument"], event["pitch"])] += 1

    ticks = sorted(set(expected_by_tick) | set(actual_by_tick))
    missing: List[dict] = []
    extra: List[dict] = []
    wrong: List[dict] = []
    matched = 0
    total = sum(sum(counter.values()) for counter in expected_by_tick.values())
    for tick in ticks:
        expected_counter = expected_by_tick.get(tick, Counter()).copy()
        actual_counter = actual_by_tick.get(tick, Counter()).copy()
        # 完全一致的先抵消
        for key in list(expected_counter):
            if key in actual_counter:
                count = min(expected_counter[key], actual_counter[key])
                expected_counter[key] -= count
                actual_counter[key] -= count
                matched += count
                if expected_counter[key] <= 0:
                    del expected_counter[key]
                if actual_counter[key] <= 0:
                    del actual_counter[key]
        if expected_counter and actual_counter:
            wrong.append({
                "tick": tick,
                "expected": sorted(expected_counter.elements()),
                "actual": sorted(actual_counter.elements()),
            })
        if expected_counter:
            missing.extend({"tick": tick, "note": list(item)}
                           for item in expected_counter.elements())
        if actual_counter:
            extra.extend({"tick": tick, "note": list(item)}
                         for item in actual_counter.elements())

    return {
        "total_expected": total,
        "total_actual": sum(sum(counter.values())
                            for counter in actual_by_tick.values()),
        "matched": matched,
        "match_rate": (matched / total) if total else 0.0,
        "missing": missing,
        "extra": extra,
        "wrong": wrong,
        "offset": offset,
    }
