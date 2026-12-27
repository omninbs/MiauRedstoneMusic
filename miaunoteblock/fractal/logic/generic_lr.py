"""Generic LR decomposition over complete score time-columns.

This module is deliberately independent of Minecraft geometry.  A column keeps
all simultaneous notes and multiplicities together, so chord and multi-instrument
repetition is discovered before physical compilation.  Candidates are immutable
and can be consumed by a scheduler or a residual layout backend.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Iterable, Mapping, Sequence

Event = tuple[int, int, int]
Tone = tuple[int, int]


@dataclass(frozen=True)
class TimeColumn:
    tick: int
    events: tuple[tuple[Tone, int], ...] = ()

    @classmethod
    def from_counter(cls, tick: int, events: Counter) -> "TimeColumn":
        return cls(int(tick), tuple(sorted(((tuple(k), int(v)) for k, v in events.items() if v), key=lambda x: x[0])))

    def counter(self) -> Counter:
        return Counter({tuple(k): v for k, v in self.events})

    @property
    def empty(self) -> bool:
        return not self.events


@dataclass(frozen=True)
class ModuleCandidate:
    start: int
    length: int
    signature_kind: str
    signature: tuple
    calls: tuple[int, ...]
    transposes: tuple[int, ...] = ()
    covered_events: int = 0
    unique_events: int = 0
    score: float = 0.0

    @property
    def repetitions(self) -> int:
        return len(self.calls)

    @property
    def saved_events(self) -> int:
        return max(0, self.covered_events - self.unique_events)


def columns_from_events(events: Mapping | Iterable[Event], *, start: int | None = None, stop: int | None = None) -> tuple[TimeColumn, ...]:
    """Build contiguous tick columns from Counter-like or iterable events.

    Input events are ``(tick, instrument, key)`` triples.  A mapping may map
    triples to multiplicities; an iterable contributes one occurrence each.
    """
    counts: Counter = Counter()
    if hasattr(events, "items"):
        for key, value in events.items():
            if len(key) != 3 or int(value) <= 0:
                continue
            counts[tuple(map(int, key))] += int(value)
    else:
        for key in events:
            if len(key) != 3:
                raise ValueError("events must contain (tick, instrument, key)")
            counts[tuple(map(int, key))] += 1
    if not counts:
        return ()
    lo = min(t for t, _, _ in counts) if start is None else int(start)
    hi = max(t for t, _, _ in counts) if stop is None else int(stop)
    if hi < lo:
        raise ValueError("stop precedes start")
    by_tick: dict[int, Counter] = defaultdict(Counter)
    for (tick, inst, key), n in counts.items():
        if lo <= tick <= hi:
            by_tick[tick][inst, key] += n
    return tuple(TimeColumn.from_counter(t, by_tick[t]) for t in range(lo, hi + 1))


def _window(columns: Sequence[TimeColumn], start: int, length: int) -> Sequence[TimeColumn]:
    if start < 0 or length < 1 or start + length > len(columns):
        raise ValueError("window outside columns")
    return columns[start:start + length]


def _pitch_anchor(window: Sequence[TimeColumn]) -> int:
    """Return the lowest sounding key without expanding event multiplicities."""
    return min((key for col in window for (_, key), _count in col.events), default=0)


def column_signature(column: TimeColumn, kind: str, anchor: int = 0) -> tuple:
    events = column.counter()
    if kind == "exact":
        return tuple(sorted((inst, key, count) for (inst, key), count in events.items()))
    if kind == "interval":
        return tuple(sorted((inst, key - anchor, count) for (inst, key), count in events.items()))
    if kind == "rhythm":
        by_instrument = Counter()
        for (inst, _key), count in events.items():
            by_instrument[inst] += count
        return tuple(sorted(by_instrument.items()))
    raise ValueError(f"unknown signature kind: {kind}")


def window_signature(columns: Sequence[TimeColumn], start: int, length: int, kind: str) -> tuple:
    window = _window(columns, start, length)
    anchor = _pitch_anchor(window) if kind == "interval" else 0
    return tuple(column_signature(col, kind, anchor) for col in window)


def event_count(columns: Sequence[TimeColumn], start: int, length: int) -> int:
    return sum(sum(n for _, n in col.events) for col in _window(columns, start, length))


def _compatible_interval(a: Sequence[TimeColumn], b: Sequence[TimeColumn]) -> int | None:
    tones_a = [(inst, key) for col in a for (inst, key), _ in col.events]
    tones_b = [(inst, key) for col in b for (inst, key), _ in col.events]
    if not tones_a or not tones_b:
        return 0
    return min(key for _, key in tones_b) - min(key for _, key in tones_a)


def find_candidates(columns: Sequence[TimeColumn], *, min_length: int = 2, max_length: int | None = None,
                    min_repetitions: int = 2, kinds: Sequence[str] = ("exact", "interval", "rhythm"),
                    max_candidates: int = 256) -> tuple[ModuleCandidate, ...]:
    """Find repeated complete-column windows at arbitrary starts.

    Windows are grouped by their chosen signature, then maximal non-overlapping
    calls are retained.  Exact, transposed-interval and rhythm signatures are
    all returned; callers can choose a physical backend later.
    """
    n = len(columns)
    if n == 0:
        return ()
    max_length = min(n, max_length or n)
    min_length = max(1, int(min_length))
    found: list[ModuleCandidate] = []
    # Short inputs are cheap enough to search exhaustively, which matters for
    # arbitrary phrase lengths such as 5 and 7.  On long scores keep exhaustive
    # coverage for small windows, then switch to a sparse structural ladder.
    ladder = (48, 64, 96, 128, 192, 256)
    if n <= 512:
        lengths = tuple(range(min_length, max_length + 1))
    else:
        short_stop = min(max_length, 32)
        lengths = tuple(range(min_length, short_stop + 1))
        lengths += tuple(x for x in ladder if max(33, min_length) <= x <= max_length)
        if max_length > 32 and max_length not in lengths:
            lengths += (max_length,)
    for kind in kinds:
        for length in lengths:
            groups: dict[tuple, list[int]] = defaultdict(list)
            for start in range(0, n - length + 1):
                sig = window_signature(columns, start, length, kind)
                if any(sig):
                    groups[sig].append(start)
            for sig, starts in groups.items():
                if len(starts) < min_repetitions:
                    continue
                calls: list[int] = []
                for start in starts:
                    if not calls or start >= calls[-1] + length:
                        calls.append(start)
                if len(calls) < min_repetitions:
                    continue
                body_events = event_count(columns, calls[0], length)
                covered = body_events * len(calls)
                score = (body_events * (len(calls) - 1)) / max(1, length)
                transposes = ()
                if kind == "interval":
                    base = _window(columns, calls[0], length)
                    transposes = tuple(_compatible_interval(base, _window(columns, p, length)) or 0 for p in calls)
                found.append(ModuleCandidate(calls[0], length, kind, sig, tuple(calls), transposes,
                                             covered, body_events, score))
    found.sort(key=lambda c: (c.score, c.length, c.covered_events), reverse=True)
    unique: list[ModuleCandidate] = []
    seen: set[tuple] = set()
    for candidate in found:
        key = (candidate.signature_kind, candidate.signature, candidate.calls)
        if key in seen:
            continue
        seen.add(key); unique.append(candidate)
        if len(unique) >= max_candidates:
            break
    return tuple(unique)


def select_candidates(candidates: Sequence[ModuleCandidate], *, beam_width: int = 64) -> tuple[ModuleCandidate, ...]:
    """Weighted non-overlap set cover over candidate calls."""
    beam: list[tuple[float, tuple[ModuleCandidate, ...], frozenset[int]]] = [(0.0, (), frozenset())]
    for cand in sorted(candidates, key=lambda c: c.score, reverse=True):
        next_beam = list(beam)
        occupied = frozenset(t for call in cand.calls for t in range(call, call + cand.length))
        for score, chosen, used in beam:
            if used & occupied:
                continue
            gain = cand.score - 0.01 * cand.length
            next_beam.append((score + gain, chosen + (cand,), used | occupied))
        next_beam.sort(key=lambda row: row[0], reverse=True)
        beam = next_beam[:max(1, beam_width)]
    return max(beam, key=lambda row: row[0])[1]




def candidate_events(columns: Sequence[TimeColumn], candidate: ModuleCandidate) -> Counter:
    """Return a candidate body as relative ``(tick, instrument, key)`` events."""
    body = Counter()
    base = candidate.calls[0]
    anchor = _pitch_anchor(_window(columns, base, candidate.length)) if candidate.signature_kind == 'interval' else 0
    for rel, col in enumerate(_window(columns, base, candidate.length)):
        for (inst, key), count in col.events:
            if candidate.signature_kind == 'interval':
                key -= anchor
            body[rel, inst, key] += count
    return body


def expand_candidate(columns: Sequence[TimeColumn], candidate: ModuleCandidate) -> Counter:
    """Expand executable candidates into column-relative score coordinates.

    Returned ticks are indexes relative to ``columns[0]``.  ``interval``
    transposes are offsets from the first call's pitch anchor.  ``rhythm`` is an
    analysis-only signature and therefore has no executable pitch expansion.
    """
    if candidate.signature_kind == 'rhythm':
        raise ValueError('rhythm candidates are analysis-only and cannot be expanded')
    out = Counter()
    body = candidate_events(columns, candidate)
    if candidate.signature_kind == 'interval':
        base_anchor = _pitch_anchor(_window(columns, candidate.calls[0], candidate.length))
        if len(candidate.transposes) != len(candidate.calls):
            raise ValueError('interval candidate transposes must match calls')
        for call, transpose in zip(candidate.calls, candidate.transposes):
            for (rel, inst, key), count in body.items():
                out[call + rel, inst, key + base_anchor + transpose] += count
    else:
        for call in candidate.calls:
            for (rel, inst, key), count in body.items():
                out[call + rel, inst, key] += count
    return out


def greedy_module_plan(events: Mapping | Iterable[Event], *, min_length: int = 2, max_length: int = 128,
                       max_modules: int = 16, min_repetitions: int = 2) -> tuple[tuple[Counter, tuple[int, ...], ModuleCandidate], ...]:
    """Select non-overlapping exact/interval modules and append no residual.

    The returned bodies are relative to their first call.  A caller can subtract
    each expanded body from the source Counter and compile the remaining events
    with its residual backend.  Interval candidates are exposed for analysis,
    but only exact candidates are normally emitted by the current note-bank
    compiler unless pitch substitution is explicitly supported.
    """
    source = Counter()
    if hasattr(events, 'items'):
        source.update({tuple(map(int, k)): int(v) for k, v in events.items() if int(v) > 0})
    else:
        source.update(tuple(map(int, e)) for e in events)
    cols = columns_from_events(source)
    if not cols:
        return ()
    candidates = find_candidates(cols, min_length=min_length, max_length=min(max_length, len(cols)),
                                 min_repetitions=min_repetitions, kinds=('exact', 'interval', 'rhythm'),
                                 max_candidates=1024)
    chosen: list[tuple[Counter, tuple[int, ...], ModuleCandidate]] = []
    rest = source.copy()
    used_ticks: set[int] = set()
    for candidate in candidates:
        if len(chosen) >= max_modules:
            break
        if candidate.signature_kind not in ('exact', 'interval'):
            continue
        expanded = expand_candidate(cols, candidate)
        tick_origin = cols[0].tick
        absolute = Counter()
        for (column_index, inst, key), count in expanded.items():
            absolute[tick_origin + column_index, inst, key] += count
        if any(absolute[key] > rest[key] for key in absolute):
            continue
        occupied = {t for call in candidate.calls for t in range(call, call + candidate.length)}
        if used_ticks & occupied:
            continue
        body = candidate_events(cols, candidate)
        if body.total() * (len(candidate.calls) - 1) < max(2, source.total() // 100):
            continue
        rest -= absolute
        used_ticks |= occupied
        chosen.append((body, tuple(call - candidate.calls[0] for call in candidate.calls), candidate))
    return tuple(chosen)


__all__ = ["TimeColumn", "ModuleCandidate", "columns_from_events", "column_signature",
           "window_signature", "event_count", "find_candidates", "select_candidates",
           "candidate_events", "expand_candidate", "greedy_module_plan"]
