"""Compile a finite score into tapped delay lines. All input times are 10 TPS.

Each address is a collection of (offset, instrument, key) triples. A single
launch fans out to independent rows; rows do not rely on a global address
counter. The output conditioner reshapes pulses after the OR junctions.
"""
from collections import Counter, defaultdict

from .physical import STONE, _bulb, _comp, _note, _put, _rep, _support


def _line(w, x, z, delay, cap=4):
    """Lay the minimum number of eastbound repeaters; return next x."""
    if delay < 0:
        raise ValueError('insufficient timing compensation')
    while delay:
        d = min(cap, delay)
        _put(w, (x, 0, z), _rep('west', d))
        x += 1
        delay -= d
    return x


def _tracks(events):
    columns = defaultdict(list)
    for t, inst, key in events:
        if type(t) is not int or t < 0 or type(inst) is not int or type(key) is not int:
            raise ValueError('expected nonnegative integer ticks and integer tones')
        columns[t].append((inst, key))
    if not columns or min(columns) != 0:
        raise ValueError('each module must start at offset zero')
    tracks = [[] for _ in range(max(map(len, columns.values())))]
    for t in sorted(columns):
        for track, tone in zip(tracks, sorted(columns[t])):
            track.append((t, tone))
    # A late first note can absorb some of the fan-out delay.
    return tracks


def _music(w, x, z, tracks, lead, cap=4):
    """One row per simultaneous note, with compensated start positions."""
    for i, track in enumerate(tracks):
        row = z + 2*i
        if len(tracks) > 1:
            if i:
                _put(w, (x, 0, row-1), _rep('north'))
            _put(w, (x, 0, row), STONE)
            u = x+1
        else:
            u = x
        previous = i-lead
        for t, tone in track:
            u = _line(w, u, row, t-previous, cap)
            _note(w, (u, 0, row), tone)
            u += 1
            previous = t


def _taps(w, x, z, starts, cap):
    """Eastbound clock, isolated southbound taps, westbound OR return.

    Each interval pays for both the outward and the return leg. The tap
    repeater itself is common to all paths, so its delay cancels out.
    """
    for i, tick in enumerate(starts):
        if i:
            gap = tick-starts[i-1]
            width = (gap + 2*cap - 1) // (2*cap)
            extra = gap-2*width
            for row, side in ((z, 'west'), (z+2, 'east')):
                for j in range(1, width+1):
                    add = min(cap-1, extra)
                    _put(w, (x+j, 0, row), _rep(side, 1+add))
                    extra -= add
            x += width+1
        _put(w, (x, 0, z), STONE)
        _put(w, (x, 0, z+1), _rep('north'))
        _put(w, (x, 0, z+2), STONE)


def _split(times):
    # A delayed repeater can stretch a pulse to 4 rt. Colour close calls
    # onto separate physical copies, including simultaneous duplicates.
    rows = []
    for tick in sorted(times):
        for row in rows:
            if tick-row[-1] >= 6:
                row.append(tick)
                break
        else:
            rows.append([tick])
    return rows


def _launch():
    return {(-2, 0, 0): 'minecraft:lever[face=wall,facing=west,powered=false]',
            (-1, 0, 0): 'minecraft:observer[facing=west,powered=false]'}


def compile_program(bank, schedule):
    """Build (world, stats) for (tick, address) calls, allowing chords/overlap."""
    calls = defaultdict(list)
    for tick, name in schedule:
        if type(tick) is not int or tick < 0 or name not in bank:
            raise ValueError(f'invalid call {(tick, name)}')
        calls[name].append(tick)
    if not calls:
        raise ValueError('empty schedule')
    rows = []
    for name, times in calls.items():
        tracks = _tracks(bank[name])
        fan = 0 if len(tracks) == 1 else max(i+1-s[0][0] for i, s in enumerate(tracks))
        for starts in _split(times):
            rows.append((name, starts, tracks, fan))
    rows.sort(key=lambda r: r[1][0]-r[3])
    # Launch spine advances one rt per two z blocks. Reserve at least one
    # eastbound repeater before each first tap, then pay tap + filter (3 rt).
    spine = 0
    lead = 0
    layout = []
    for name, starts, tracks, fan in rows:
        layout.append((spine, name, starts, tracks, fan))
        lead = max(lead, spine + 4 + fan - starts[0])
        spine += 3 + len(tracks)
    w = _launch()
    for k in range(layout[-1][0]+1):
        if k:
            _put(w, (0, 0, 2*k-1), _rep('north'))
        _put(w, (0, 0, 2*k), STONE)
    routes = []
    total = 0
    for k, name, starts, tracks, fan in layout:
        z = 2*k
        delay = lead + starts[0] - k - 3 - fan
        # Leave more than one repeater delay low between consecutive pulses.
        # Paper merged pulses 8 rt apart on a chain of 4 rt repeaters.
        gap = min((b-a for a, b in zip(starts, starts[1:])), default=9)
        cap = min(4, (gap-1)//2)
        x = _line(w, 1, z, delay, cap)
        _taps(w, x, z, starts, cap)
        _put(w, (x, 0, z+3), _bulb(False))
        _put(w, (x, 0, z+4), _comp('north'))
        _put(w, (x, 0, z+5), 'minecraft:observer[facing=north,powered=false]')
        _music(w, x, z+6, tracks, fan, cap)
        total += len(starts)*sum(map(len, tracks))
        routes.append(dict(address=name, starts=starts, tracks=len(tracks), cap_rt=cap,
                           bulb=(x, 0, z+3), spine_rt=k, delay_rt=delay, fan_rt=fan))
    _support(w)
    return w, dict(lever=(-2, 0, 0), lead_gt=2*(1+lead), notes=total,
                   blocks=len(w), routes=routes)


def voice_program(report, indices):
    """Extract complete top-level voice plans without dropping chord members."""
    bank, calls = {}, []
    for index in indices:
        if type(index) is not int or not 0 <= index < len(report['voices']) or index in bank:
            raise ValueError('expected unique top-level voice indices')
        v = report['voices'][index]
        bank[index] = [(off, tone[0], tone[1]) for off, tone, _ in v['events']]
        calls.extend((t, index) for t in v['activation_ticks'])
    origin = min(t for t, _ in calls)
    return bank, sorted((t-origin, i) for t, i in calls), origin


def _paired(events, distance):
    """Match occurrences once, even for triples or duplicate chord members."""
    rest = Counter(events)
    shared = []
    for event in events:
        t, i, key = event
        other = (t+distance, i, key)
        if rest[event] and rest[other]:
            rest[event] -= 1
            rest[other] -= 1
            shared.append(event)
    if not shared:
        return None
    bank, calls = {}, []
    for name, part in [('shared', shared), ('residual', sorted(rest.elements()))]:
        if part:
            start = part[0][0]
            bank[name] = [(t-start, i, key) for t, i, key in part]
            calls.append((start, name))
            if name == 'shared':
                calls.append((start+distance, name))
    return bank, calls


def _linear(events):
    first = events[0][0]
    tracks = _tracks([(t-first, i, key) for t, i, key in events])
    fan = 0 if len(tracks) == 1 else max(i+1-s[0][0] for i, s in enumerate(tracks))
    w = _launch()
    x = _line(w, 0, 0, first)
    _music(w, x, 0, tracks, fan)
    _support(w)
    return w, dict(lever=(-2, 0, 0), lead_gt=2*(1+fan), notes=len(events),
                   blocks=len(w), routes=[])


def compile_clip(song, start, stop, report):
    """Choose a complete polyphonic [start, stop) layout by placed cost.

    A report proposes lags, never the output notes. Match on the input song
    again so that overlapping plans and metadata patches cannot lose voices.
    """
    if type(start) is not int or type(stop) is not int or not 0 <= start < stop:
        raise ValueError('expected a nonempty interval of integer ticks')
    events = sorted((n.tick-start, *n.pitch_key) for n in song.notes if start <= n.tick < stop)
    if not events:
        raise ValueError('empty clip')
    best, stats = _linear(events)
    choice = 'linear'
    costs = {choice: len(best)}
    distances = set(report.get('rhythm', {}).get('top_distances', [])[:12])
    for v in report.get('voices', []):
        times = v['activation_ticks']
        distances.update(b-a for a, b in zip(times, times[1:]) if start <= a < b < stop)
    for d in sorted(distances):
        if type(d) is not int or not 6 <= d < stop-start:
            continue
        plan = _paired(events, d)
        if not plan:
            continue
        bank, calls = plan
        w, m = compile_program(bank, calls)
        name = f'lag_{d}'
        costs[name] = len(w)
        if len(w) < len(best):
            best, stats, choice = w, m, name
    return best, dict(stats, choice=choice, costs=costs, saved_blocks=costs['linear']-len(best),
                      interval=[start, stop])
