"""NBS 读取、时间重采样与多音轨输入层。

与 ``nbs-fractal`` 的做法一致：先把歌曲重采样到红石 tick（10 t/s），
再按每个 tick 的音符数拆成若干条「播放线」。每条线最终铺成一条 compact
蛇形轨道，线之间沿 Y 每 4 格堆叠。
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Tuple

import pynbs


def _patched_read_string(self):
    """pynbs 读字符串：优先 UTF-8，失败回退 cp1252（部分 NBS 用本地编码）。"""
    length_bytes = self.fileobj.read(4)
    if len(length_bytes) < 4:
        return ""
    length = struct.unpack('<i', length_bytes)[0]
    raw = self.fileobj.read(length)
    try:
        return raw.decode('utf-8')
    except UnicodeDecodeError:
        return raw.decode('cp1252', errors='replace')


pynbs.Parser.read_string = _patched_read_string

REDSTONE_TICK_RATE = 10.0


@dataclass(frozen=True)
class NotePoint:
    tick: int
    instrument: int
    key: int
    velocity: int = 100
    panning: int = 100
    layer: int = 0

    @property
    def tone(self) -> tuple:
        return self.instrument, self.key, self.velocity, self.panning

    @property
    def pitch_key(self) -> Tuple[int, int]:
        return self.instrument, self.key


@dataclass
class Song:
    path: str
    tempo: float
    length: int
    loop: bool
    notes: List[NotePoint] = field(default_factory=list)
    layer_count: int = 0
    warnings: List[dict] = field(default_factory=list)

    @property
    def redstone_ticks(self) -> int:
        return max((note.tick for note in self.notes), default=0) + 1


def normalize_note_key(key: int) -> tuple[int, bool]:
    """Fold an NBS key into the 25-note Note Block range, preserving pitch class."""
    original = int(key)
    pitch_class = (original - 33) % 12
    candidates = [note for note in range(33, 58) if (note - 33) % 12 == pitch_class]
    normalized = min(candidates, key=lambda note: (abs(note-original), note))
    return normalized, normalized != original


def _round_half_up(value: float) -> int:
    return int(value + 0.5)


def load_song(path: str, tick_rate: float = REDSTONE_TICK_RATE,
              native_ticks: bool = False) -> Song:
    """读取 NBS 并重采样到 ``tick_rate`` 个 tick/秒。

    ``native_ticks=True`` 时保留原始 tick 网格（旧生成器行为）。
    """
    raw = pynbs.read(path)
    tempo = float(raw.header.tempo or 10.0)
    scale = 1.0 if native_ticks else tick_rate / tempo
    notes: List[NotePoint] = []
    warnings = []
    for note in raw.notes:
        instrument = int(note.instrument)
        if instrument < 0 or instrument > 19:
            warnings.append(dict(kind='unsupported-instrument',instrument=instrument,
                                 tick=int(note.tick)))
            continue
        tick = note.tick if native_ticks else _round_half_up(note.tick * scale)
        original_key = int(note.key)
        key, folded = normalize_note_key(original_key)
        if folded:
            warnings.append(dict(kind='pitch-folded',instrument=instrument,
                                 tick=int(tick),original=original_key,normalized=key))
        notes.append(NotePoint(
            tick=int(tick),
            instrument=instrument,
            key=key,
            velocity=int(getattr(note, "velocity", 100) or 100),
            panning=int(getattr(note, "panning", 100) or 100),
            layer=int(getattr(note, "layer", 0) or 0),
        ))
    notes.sort(key=lambda item: (item.tick, item.layer, item.key, item.instrument))
    return Song(path=path, tempo=tempo,
                length=int(raw.header.song_length or 0),
                loop=bool(getattr(raw.header, "loop", False)),
                notes=notes, layer_count=len(raw.layers), warnings=warnings)


def split_lines(notes: Iterable[NotePoint], per_tick: int = 2) -> List[List[Tuple[int, tuple]]]:
    """按「每条线每 tick 最多 ``per_tick`` 个音」把音符拆成并行播放线。

    返回每条线的 ``(tick, tone)`` 列表（已排序）。线数 = 最大同时音数 /
    ``per_tick``，这样同一 tick 的音符落在不同线上、时间轴一致。
    """
    if per_tick < 1:
        raise ValueError("per_tick 必须 >= 1")
    buckets: Dict[int, List[NotePoint]] = {}
    for note in notes:
        buckets.setdefault(note.tick, []).append(note)
    lines: List[List[Tuple[int, tuple]]] = []
    for tick in sorted(buckets):
        group = sorted(buckets[tick], key=lambda n: (n.layer, n.key, n.instrument))
        for index, note in enumerate(group):
            line_index = index // per_tick
            while len(lines) <= line_index:
                lines.append([])
            lines[line_index].append((tick, note.tone))
    for line in lines:
        line.sort(key=lambda item: item[0])
    return [line for line in lines if line]


def group_by_layer(notes: Iterable[NotePoint]) -> Dict[int, List[NotePoint]]:
    groups: Dict[int, List[NotePoint]] = {}
    for note in notes:
        groups.setdefault(note.layer, []).append(note)
    return groups
