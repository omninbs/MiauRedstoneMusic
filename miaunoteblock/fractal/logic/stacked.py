"""Fold placed eastbound music rows into glass-riser switchbacks (Java)."""
from .physical import _put
from .program import _linear, _paired, compile_program
from ..render import world_bounds


def _riser(w, x, y, z, sign):
    """A four-block climb. Glass leaves the lower dust's upward link open."""
    for dy in range(5):
        u = x + sign * (1 + dy % 2)
        west, east = 'side', 'side'
        if dy < 4:
            if (dy % 2 == 0) == (sign > 0):
                east = 'up'
            else:
                west = 'up'
        _put(w, (u, y+dy-1, z), 'minecraft:glass')
        _put(w, (u, y+dy, z), f'minecraft:redstone_wire[east={east},north=none,power=0,south=none,west={west}]')


def fold_rows(world, width=40):
    """Fold only music tails of compile_program/clip, preserving all launch cells."""
    if type(width) is not int or width < 8:
        raise ValueError('width must be at least 8')
    w = world.copy()
    rows = {}
    for (x, y, z), block in world.items():
        if 'note_block[' in block:
            if y != 0:
                raise ValueError('expected flat music rows')
            rows[z] = min(rows.get(z, x), x)
    turns = 0
    for z, first in rows.items():
        # Long rests before the first note also belong to this music row.
        while 'repeater[facing=west,' in world.get((first-1, 0, z), ''):
            first -= 1
        columns = []
        x = first
        while (x, 0, z) in world:
            state = world[x, 0, z]
            if 'note_block[' not in state and 'repeater[facing=west,' not in state:
                raise ValueError('expected eastbound notes and repeaters')
            columns.append([(h, world[x, h, z]) for h in (0, -1, -2) if (x, h, z) in world])
            x += 1
        if len(columns) <= width:
            continue
        for j, column in enumerate(columns):
            for h, _ in column:
                del w[first+j, h, z]
        pos, x, y, sign = 0, first, 0, 1
        while pos < len(columns):
            room = first+width-x if sign == 1 else x-first+1
            stop = min(len(columns), pos+room)
            if stop < len(columns) and 'note_block[' in columns[stop][0][1]:
                stop -= 1  # top dust must feed a repeater, not a note
            if stop <= pos:
                raise ValueError('no legal turn')
            for column in columns[pos:stop]:
                for h, state in column:
                    if sign < 0:
                        state = state.replace('facing=west', 'facing=east')
                    _put(w, (x, y+h, z), state)
                x += sign
            pos = stop
            if pos < len(columns):
                x -= sign
                _riser(w, x, y, z, sign)
                turns += 1
                y += 4
                sign = -sign
    return w, dict(turns=turns, width=width, size=world_bounds(w)['size'], blocks=len(w))


def split_lags(events, distances):
    """Take disjoint pairs at each successive lag, keeping the residual once."""
    bank, calls = {}, []
    rest = sorted(events)
    for idx, d in enumerate(distances):
        if type(d) is not int or d < 6:
            raise ValueError('expected integer lags >= 6')
        plan = _paired(rest, d)
        if not plan:
            return None
        parts, times = plan
        shared = f'shared_{idx}'
        bank[shared] = parts['shared']
        calls.extend((t, shared) for t, name in times if name == 'shared')
        rest = [(t+off, i, k) for t, name in times if name == 'residual'
                for off, i, k in parts[name]]
    if rest:
        first = rest[0][0]
        bank['residual'] = [(t-first, i, k) for t, i, k in rest]
        calls.append((first, 'residual'))
    return bank, sorted(calls)


def compile_stacked(song, start, stop, report, *, widths=(32, 48, 64), limit=96, beam=3):
    """Minimize placed blocks under a hard three-axis cap; search up to two lags."""
    if type(start) is not int or type(stop) is not int or not 0 <= start < stop:
        raise ValueError('invalid interval')
    if type(beam) is not int or beam < 0:
        raise ValueError('invalid beam width')
    widths = sorted(set(widths), reverse=True)
    events = sorted((n.tick-start, *n.pitch_key) for n in song.notes if start <= n.tick < stop)
    if not events:
        raise ValueError('empty score')
    lags = set(report.get('rhythm', {}).get('top_distances', [])[:12])
    for voice in report.get('voices', []):
        times = voice['activation_ticks']
        lags.update(b-a for a, b in zip(times, times[1:]) if start <= a < b < stop)
    lags = sorted(d for d in lags if type(d) is int and 6 <= d < stop-start)
    best = None
    costs = {}
    ranked = []

    def consider(distances, world, timing):
        nonlocal best
        name = '+'.join(map(str, distances)) or 'linear'
        flat = world_bounds(world)['size']
        rank = len(world)
        costs[name] = None
        for width in widths:
            folded, data = fold_rows(world, width)
            if max(data['size']) > limit:
                continue
            cost = len(folded)
            if costs[name] is not None and cost >= costs[name]:
                continue
            costs[name] = rank = cost
            if best is None or cost < len(best[0]):
                best = folded, dict(timing, **data, choice=name, flat_size=flat,
                                     flat_blocks=len(world), interval=(start, stop))
        if len(distances) == 1 and costs[name] is not None:
            ranked.append((rank, distances[0]))

    consider((), *_linear(events))
    for d in lags:
        plan = split_lags(events, (d,))
        if plan:
            consider((d,), *compile_program(*plan))
    shortlist = [d for _, d in sorted(ranked)[:beam]]
    for a in shortlist:
        for b in shortlist:
            if a != b:
                plan = split_lags(events, (a, b))
                if plan:
                    consider((a, b), *compile_program(*plan))
    if best is None:
        raise ValueError('no layout fits the requested dimensions')
    world, info = best
    info['costs'] = costs
    info['saved_blocks'] = None if costs['linear'] is None else costs['linear'] - len(world)
    return world, info
