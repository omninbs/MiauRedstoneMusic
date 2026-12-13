"""20 game-tick score compiler. Never align on an observed first note."""
from collections import Counter, defaultdict
from math import dist

import pynbs
from .. import nbs  # UTF-8 parser registration
from ..render import world_bounds
from .physical import _put, _rep, _support, _bulb, _comp, STONE
from .program import compile_program, _music, _tracks
from .stacked import fold_rows, split_lags


def read_events(path, start=0, stop=None):
    if type(start) is not int or start < 0 or (stop is not None and
            (type(stop) is not int or stop <= start)):
        raise ValueError('expected a nonempty [start,stop) in game ticks')
    src = pynbs.read(str(path))
    centi = round(src.header.tempo * 100)
    if centi <= 0:
        raise ValueError('invalid NBS tempo')
    events = []
    instants = {}
    for n in src.notes:
        t, rem = divmod(n.tick * 2000, centi)
        t += int(2*rem >= centi)
        if t < start or (stop is not None and t >= stop):
            continue
        if not (0 <= n.instrument < 16 and 33 <= n.key <= 57):
            raise ValueError(f'unsupported NBS note at {n.tick}: {n.instrument}/{n.key}')
        if instants.setdefault(t, n.tick) != n.tick:
            raise ValueError(f'distinct onsets collide at {t} gt')
        events.append((t-start, n.instrument, n.key))
    return sorted(events)


def _branch(events, distances, width):
    """Compile a parity bank, preserving its absolute offset including rests."""
    if not distances:
        first = events[0][0]
        tracks = _tracks([(t-first,i,k) for t,i,k in events])
        fan = max(1, max(j+1-row[0][0] for j,row in enumerate(tracks)))
        flat = {(0,0,0):_bulb(False), (0,0,1):_comp('north'),
                (0,0,2):'minecraft:observer[facing=north,powered=false]'}
        if len(tracks) == 1:
            flat[0,0,3] = STONE
        _music(flat,int(len(tracks)==1),3,tracks,fan+first)
        folded, info = fold_rows(_support(flat),width)
        return folded, dict(routes=[dict(address='direct',tracks=len(tracks))],
                            base_rt=2+fan, turns=info['turns'],lags_rt=(),blocks=len(folded))
    plan = split_lags(events, distances)
    if not plan:
        raise ValueError('no pairs for lag')
    bank, calls = plan
    replay = Counter((t+off,i,k) for t,name in calls for off,i,k in bank[name])
    if replay != Counter(events):
        raise ValueError('branch reconstruction lost events')
    flat, meta = compile_program(bank, calls)
    del flat[-2,0,0], flat[-1,0,0]
    folded, info = fold_rows(flat, width)
    return folded, dict(routes=meta['routes'], base_rt=meta['lead_gt']//2 - 1,
                        turns=info['turns'], lags_rt=distances, blocks=len(folded))


def _central_launch(w, x, height, *, splitter=True):
    # Continuous downslope westward dust; repeaters require a level entry.
    lever = (x,height,0)
    _put(w,lever,'minecraft:lever[face=wall,facing=east,powered=false]')
    _put(w,(x-1,height,0),'minecraft:observer[facing=east,powered=false]')
    for z in (-1,0,1):
        for u in (x,x+1,x+2):
            _put(w,(u,height-1,z),'minecraft:yellow_concrete')
    repeaters = set(range(3,x-2,12))
    steps = [u for u in range(4,x-2) if u not in repeaters and u+1 not in repeaters]
    if not 0 <= height <= len(steps):
        raise ValueError('launch platform too high')
    y = 0
    for u in range(3,x-1):
        if u in repeaters:
            state = _rep('east')
        else:
            east = 'up' if u in steps[:height] else 'side'
            state = f'minecraft:redstone_wire[east={east},north=none,power=0,south=none,west=side]'
        _put(w,(u,y,0),state)
        if u in steps[:height]:
            y += 1
    _put(w,(2,0,0),STONE)
    if not splitter:
        return lever, 2*(1+len(repeaters))
    _put(w,(1,0,0),'minecraft:iron_trapdoor[facing=west,half=top,open=false,powered=false,waterlogged=false]')
    for u in (1,2):
        _put(w,(u,1,0),'minecraft:scaffolding[bottom=false,distance=0,waterlogged=false]')
    _put(w,(1,1,1),'minecraft:observer[facing=north,powered=false]')
    return lever, 2*(1+len(repeaters))


def _assemble(parts, width):
    # First bank starts after two repeaters. Second starts after the support
    # update (1 gt), observer (2 gt) and a repeater, hence one game tick later.
    lead = max(part[1]['base_rt'] for part in parts.values()) + 2
    w, banks = {}, {}
    for parity, (row,meta) in parts.items():
        sign = 1 if parity else -1
        x = 2-parity
        delay = lead-meta['base_rt']-parity
        z = 1+parity
        while delay:
            d = min(4,delay - int(z < 2))
            _put(w,(x,parity,sign*z),_rep('north' if parity else 'south',d))
            z += 1
            delay -= d
        for (a,b,c), block in row.items():
            if not parity:
                # Northbound observers would load before their comparators.
                # Take the output vertically, above the installed comparator.
                if not meta['lags_rt']:
                    if c == 2 and a == 0 and b == 0:
                        block = 'minecraft:observer[facing=down,powered=false]'
                        b,c = 1,1
                    elif c >= 3:
                        b,c = b+2,c-2
                block = block.replace('facing=north','facing=TMP').replace(
                    'facing=south','facing=north').replace('facing=TMP','facing=south')
            _put(w,(x+a,parity+b,sign*(z+c)),block)
        banks[parity] = dict(meta, origin=(x,parity,sign*z), sign=sign)
    notes = [p for p,v in w.items() if 'note_block[' in v]
    xx, yy, zz = zip(*notes)
    x = max(9, (max(xx)+min(xx))//2 - 1)
    h = min(max(0,(max(yy)+min(yy))//2-1),sum(1 for u in range(4,x-2) if (u-3)%12 not in (0,11)))
    lever, entry_gt = _central_launch(w,x,h)
    _support(w)
    if any((a,b+1,c) in w for a,b,c in notes):
        raise ValueError('blocked note block')
    # Stand on the middle square of the 3x3 yellow platform, facing west.
    ear = (x+1,h+1.12,0)
    radius = max(dist(ear,p) for p in notes)
    # Lower X is pasted first. Install the lever before its observer.
    def mirror(s):
        return s.replace('east','TMP').replace('west','east').replace('TMP','west')
    w = {(-a,b,c): mirror(state) for (a,b,c),state in w.items()}
    for bank in banks.values():
        a,b,c = bank['origin']
        bank['origin'] = (-a,b,c)
    return w, dict(lever=(-x,h,0), ear=(-x-1,h+1.12,0), radius=round(radius,3), width=width,
                   lead_gt=entry_gt+2*lead, sound_lead_gt=entry_gt+2*lead-1,
                   banks=banks, blocks=len(w),
                   note_blocks=len(notes), size=world_bounds(w)['size'])


def compile20(events, *, width=46, lags=None):
    groups = defaultdict(list)
    for gt,i,k in sorted(events):
        if type(gt) is not int or gt < 0:
            raise ValueError('expected nonnegative game ticks')
        groups[gt%2].append((gt//2,i,k))
    if not groups:
        raise ValueError('no notes')
    if lags and any(p != 1 or p not in groups for p in lags):
        raise ValueError('tapped reuse requires a populated southbound odd bank')
    parts = {p:_branch(es, (lags or {}).get(p,()), width) for p,es in groups.items()}
    return _assemble(parts,width)


def main():
    import argparse
    import json
    from ..render import save_schem
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('nbs')
    parser.add_argument('schem')
    parser.add_argument('--start', type=int, default=0)
    parser.add_argument('--stop', type=int)
    parser.add_argument('--width', type=int, default=46)
    parser.add_argument('--odd-lag-rt', type=int, action='append')
    parser.add_argument('--max-radius', type=float, default=46)
    args = parser.parse_args()
    events = read_events(args.nbs, args.start, args.stop)
    w, m = compile20(events, width=args.width,
                     lags={1:args.odd_lag_rt} if args.odd_lag_rt else None)
    if m['radius'] > args.max_radius:
        parser.error(f"radius {m['radius']} exceeds {args.max_radius}; change width or interval")
    save_schem(w, args.schem)
    print(json.dumps(m, indent=2))


if __name__ == '__main__':
    main()
