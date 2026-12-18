"""Sparse time × pitch cross-correlation, independent instrument channels."""
from collections import Counter, defaultdict


def correlate(columns, first, stop, *, window=105, min_gap=32, max_gap=240):
    """Convolve the piano roll with its reversed prefix, without circular wrap.

    At lag d use at most d source ticks, so the two phrases never overlap.
    Count n copies as n binary channels (dot product = min(n,m)).
    """
    peaks = Counter()
    history = defaultdict(list)
    for t in range(first, min(stop, first+window+max_gap)):
        for (inst, key), n in columns.get(t, {}).items():
            if n <= 0:
                continue
            for u, pitch, copies in history[inst]:
                gap = t-u
                if min_gap <= gap <= max_gap and u-first < gap:
                    peaks[gap, key-pitch] += min(n, copies)
            if t-first < window:
                history[inst].append((t, key, n))
    return peaks


def periods(columns, first, stop, limit=12, *, window=105):
    peaks = correlate(columns, first, stop, window=window)
    shifted = Counter()
    for (gap, delta), strength in peaks.items():
        if delta:
            shifted[gap] = max(shifted[gap], strength)
    # Only exact notes can be reused. A consistent shift is supporting
    # evidence for a variation, never permission to retune a common site.
    scores = {gap: 4*n + min(n, shifted[gap])
              for (gap, delta), n in peaks.items() if not delta}
    return sorted(scores, key=lambda gap: (-scores[gap], gap))[:limit]


def multiscale(columns, first, stop):
    """Keep short motifs and instrument-specific peaks alongside long matches."""
    result = dict.fromkeys(periods(columns, first, stop))
    for window in (16, 32, 64):
        result.update(dict.fromkeys(periods(columns, first, stop, 4, window=window)))
    channels = defaultdict(dict)
    for t in range(first, min(first+345, stop)):
        for tone, n in columns.get(t, {}).items():
            if n > 0:
                channels[tone[0]].setdefault(t, {})[tone] = n
    for inst in sorted(channels):
        result.update(dict.fromkeys(periods(channels[inst], first, stop, 2)))
    return list(result)
