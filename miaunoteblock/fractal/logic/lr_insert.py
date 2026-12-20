"""Three-wide LR branch: tap a shared note, then play a first-pass phrase."""
from collections import Counter

from .physical import _bulb, _comp, _note, _put, _rep


def insert(w, sites, bulbs, joins, cols, gap, first, stop):
    """Append lateral notes in-place, leaving score deduction to the caller.

    A dark bulb changes state on each arrival. The first rise travels down
    the side rail, the second arrival only clears it. An intervening note is
    strongly powered and can drive the next repeater, as in LR-成品.
    Only the north side has a known return path; the south neighbour is
    selected later. All local coordinates precede the caller's +2 x shift.
    """
    turn = (gap + 7) // 8 + 1
    end = min(first + gap, stop - gap)
    taken = Counter((ts[0], tone) for _, _, _, ts, tone in sites if len(ts) == 1)
    for a, y, side, times, _ in sites.copy():
        if side or y or len(times) != 2 or times[1] - times[0] != gap:
            continue
        if a <= 2 or a == turn or (a - 1, 0, -1) in w:
            continue
        # Keep one cell between rails and never cross the powered U-turn.
        limit = min(50, turn - 1) if a < turn else 50
        for x in range(a, limit + 2):
            if any((x, h, -1) in w for h in (0, 1, -1, -2)):
                limit = x - 2
                break
        if a + 2 > limit:
            continue
        t = times[0]
        last_x, last_tick = a + 1, t + 1  # comparator is a one-tick diode
        for u in range(t + 1, min(end, t + 2 + 4 * (limit - a - 2))):
            if last_x >= limit - 1 and last_x != a + 1:
                break
            if u not in cols:
                continue
            delta = cols[u] - cols.get(u + gap, Counter())
            tone = next((key for key in sorted(delta) if taken[u, key] < delta[key]), None)
            if tone is None:
                continue
            # Spread the delay over extra repeaters if the shortest path
            # would put the sounder beside a powered centre conductor.
            delay = u - last_tick
            for count in range((delay + 3) // 4, min(delay, limit - last_x - 1) + 1):
                b = last_x + count + 1
                centre = w.get((b, 0, 0))
                if centre is None or centre.startswith('minecraft:repeater['):
                    break
            else:
                continue
            if last_x == a + 1:
                _put(w, (a, 0, -1), _bulb(False))
                _put(w, (a + 1, 0, -1), _comp('west'))
                bulbs.append([a, 0, -1, [t, t + gap]])
            for x in range(last_x + 1, b):
                d = min(4, delay - (b - x - 1))
                _put(w, (x, 0, -1), _rep('west', d))
                delay -= d
            _note(w, (b, 0, -1), tone)
            sites.append([b, 0, -1, [u], tone])
            joins.append((b, u))
            taken[u, tone] += 1
            last_x, last_tick = b, u
