"""Independent, offline NBS oracle. One pass at the file's header tempo.

Keys stay in NBS coordinates (no pitch wrapping or instrument filtering).
This scores events, not velocity, panning, fine pitch, or client audibility.
"""
from collections import Counter
from fractions import Fraction

import pynbs
from miaunoteblock.fractal import nbs as _encoding_patch  # register UTF-8 string reader


def _tick(tick, tempo, rate):
    # NBS stores hundredths of a tick/s. Avoid float rounding and ties-to-even.
    numerator = tick * rate * tempo.denominator
    return (2 * numerator + tempo.numerator) // (2 * tempo.numerator)


def _source(path, start, stop):
    if type(start) is not int or start < 0 or (
            stop is not None and (type(stop) is not int or stop < start)):
        raise ValueError('expected 0 <= start <= stop in integer game ticks')
    raw = pynbs.read(path)
    tempo = Fraction(str(raw.header.tempo))
    if tempo <= 0:
        raise ValueError('NBS tempo must be positive')
    events = []
    for note in raw.notes:
        gt = _tick(note.tick, tempo, 20)
        if start <= gt and (stop is None or gt < stop):
            events.append((note.tick, gt, note.instrument, note.key))
    return tempo, events


def expected_native(path) -> Counter:
    """Full source, no tempo scaling, no filtering or first-note shift."""
    return Counter((2*n.tick, n.instrument, n.key) for n in pynbs.read(str(path)).notes)


def expected20(path, start=0, stop=None) -> Counter:
    """Quantize first, then keep [start, stop) and subtract only start (in gt)."""
    _, events = _source(path, start, stop)
    return Counter((gt - start, inst, key) for _, gt, inst, key in events)


def compare20(expected, actual, launches, lead_gt) -> dict:
    """Expand the relative score at each absolute launch plus fixed lead.

    All observations count, even before launch or after the last note. The
    global first_delta_gt (actual minus expected) never adjusts the timeline.
    """
    target = Counter()
    for launch in launches:
        for (gt, inst, key), count in expected.items():
            target[launch + lead_gt + gt, inst, key] += count
    missing, extra = target - actual, actual - target
    first_expected = min((t for (t, _, _), n in target.items() if n > 0), default=None)
    first_actual = min((t for (t, _, _), n in actual.items() if n > 0), default=None)
    delta = None if first_expected is None or first_actual is None else first_actual - first_expected

    def examples(diff):
        return [dict(gt=t, inst=i, key=k, count=diff[t, i, k])
                for t, i, k in sorted(diff)[:8]]

    return dict(expected=target.total(), actual=actual.total(), matched=(target & actual).total(),
                missing=missing.total(), extra=extra.total(), first_expected_gt=first_expected,
                first_actual_gt=first_actual, first_delta_gt=delta,
                missing_examples=examples(missing), extra_examples=examples(extra))


def source_loss(path, start=0, stop=None) -> dict:
    """Compare 10 and 20 TPS on the same source notes selected in game ticks.

    'tones' counts distinct (time, instrument, key) tuples, so pre-existing
    same-tick unisons do not inflate quantization losses. 'notes' counts all.
    """
    tempo, events = _source(path, start, stop)
    tones = {(tick, inst, key) for tick, _, inst, key in events}
    onsets = {tick for tick, _, _ in tones}
    result = dict(tempo=float(tempo), notes=len(events), raw_onsets=len(onsets), raw_tones=len(tones))
    for rate in (10, 20):
        grid = {t: _tick(t, tempo, rate) for t in onsets}
        times = len(set(grid.values()))
        unique = len({(grid[t], i, k) for t, i, k in tones})
        error = max((abs(q * tempo.numerator - t * rate * tempo.denominator)
                     for t, q in grid.items()), default=0)
        result[f'tps{rate}'] = dict(onsets=times, merged_onsets=len(onsets) - times,
                                    tones=unique, merged_tones=len(tones) - unique,
                                    max_error_ms=1000 * error / (rate * tempo.numerator))
    return result
