"""Native NBS clock: one source tick per redstone tick, independent of tempo."""
from collections import Counter, defaultdict
from math import dist

from .physical import STONE, _bulb, _comp, _rep, _put, _support, _note
from .stacked import fold_rows
from ..nbs import pynbs
from ..render import world_bounds


def _sub():
    return _comp('east').replace('compare,', 'subtract,')


def ring(period=128):
    # Two unlit bits: 00 -> 11 -> 01 -> 10 -> 00 (lit flags LSB first).
    # Only the final 00 powers the side inhibit torch during the return pulse.
    w = {(0,0,0): STONE, (0,0,1): _rep('north'), (0,0,2): STONE,
         (-1,0,2): _bulb(False), (-2,0,2): _comp('east'), (-3,0,2): _bulb(False)}
    for x in (-1,-3):
        w[x,0,3] = _comp('north')
    for x in (-3,-2,-1):
        sides = ['north','south','east','west']
        ends = {-3:['east','north','south'], -2:['east','west'], -1:['north','west']}[x]
        wire = ','.join(s+'='+('side' if s in ends else 'none') for s in sides)
        w[x,0,4] = f'minecraft:redstone_wire[{wire},power=0]'
    w[-3,0,5] = _rep('north')
    w[-3,0,6] = STONE
    w[-3,0,7] = 'minecraft:redstone_wall_torch[facing=south,lit=true]'
    w[-3,0,8] = _rep('north').replace('powered=false','powered=true')
    w[-3,0,9] = _sub()
    for z in range(3,9):
        w[0,0,z] = _rep('north',2)
    w[0,0,9] = STONE
    for x in (-1,-2):
        w[x,0,9] = _rep('east')
    # 1 + 6*2 + 2 + subtract = 16 rt to the gate output.
    left = -max(6, ((period-16+3)//4-3+1)//2)
    w[left,0,9] = w[left,0,0] = STONE
    path = [(x,9,'east') for x in range(-4,left,-1)]
    path += [(left,z,'south') for z in range(8,0,-1)]
    path += [(x,0,'west') for x in range(left+1,0)]
    extra = period-16-len(path)
    if not 0 <= extra <= len(path)*3:
        raise ValueError('period outside feedback range')
    for x,z,side in path:
        d = min(3,extra)
        w[x,0,z] = _rep(side,1+d)
        extra -= d
    # A takes the odd rises of the LR2 bulb; B subtracts the same state
    # from a delayed copy of each master pulse. Neither path idles high.
    w[1,0,0] = _rep('west')
    w[2,0,0] = STONE
    w[2,0,1] = _bulb(False)
    w[2,0,2] = _comp('north')
    w[2,0,3] = STONE
    w[3,0,3] = w[4,0,3] = _rep('west')
    w[5,0,3] = STONE
    w[5,0,2] = w[5,0,1] = _rep('south')
    w[3,0,0] = w[4,0,0] = _rep('west',4)
    w[5,0,0] = _comp('west').replace('compare,','subtract,')
    w[6,0,0] = STONE
    w[2,0,-1] = w[2,0,-2] = _rep('south')
    w[2,0,-3] = STONE
    return w


PORTS = {'A': (5,3,4,1), 'B': (6,0,10,-1), 'Loop': (2,-3,3,-1)}
COLORS = {'A':'orange', 'B':'light_blue', 'Loop':'lime'}


def split(events, period):
    parts = [Counter((t%period,i,k) for t,i,k in events if t//period == j) for j in range(4)]
    a,b = parts[0]&parts[2], parts[1]&parts[3]
    common = a&b
    score = {'A':a-common, 'B':b-common, 'Loop':common}
    # An isolated wide chord costs a full fan-out, pushing the shared line
    # away from the listener. Leave its excess voices on the one-shot bank.
    for name in ('A','B'):
        used = Counter()
        kept = Counter()
        for e in sorted(score[name].elements()):
            if used[e[0]] < 7 or score[name].total() > 100:
                kept[e] += 1
                used[e[0]] += 1
        score[name] = kept
    rest = Counter(events)
    for j in range(4):
        for (t,i,k),n in (score['B' if j%2 else 'A'] + common).items():
            rest[t+j*period,i,k] -= n
    if any(v < 0 for v in rest.values()):
        raise ValueError('overdrawn score')
    score['Main'] = +rest
    return score


def balance(events):
    columns = defaultdict(list)
    for t,i,k in events.elements():
        columns[t].append((i,k))
    count = max(max(map(len,columns.values())), min(4, (events.total()+29)//30))
    tracks = [[] for _ in range(count)]
    lengths = [0]*len(tracks)
    end = [-1]*len(tracks)
    for t,tones in sorted(columns.items()):
        order = sorted(range(len(tracks)),key=lambda i: 4*lengths[i]-end[i]+(end[i]-t)%4)
        for i,tone in zip(order,sorted(tones)):
            tracks[i].append((t,tone))
            lengths[i] += 1+(t-end[i]+3)//4
            end[i] = t
    return sorted(tracks, key=lambda r:r[0][0])


def lay(w, track, x, z, delay):
    from .program import _line
    u = x+1
    for t,tone in track:
        if delay+t < 1:
            raise ValueError('missing isolation delay')
        u = _line(w,u,z,delay+t)
        _note(w,(u,0,z),tone)
        u += 1
        delay = -t


def branch_layer(tracks, width, period):
    w = ring(period)
    ports = dict(PORTS)
    # Run the shared clock past all B tracks, keeping two air-separated rows.
    n = len(tracks['B'])
    for j in range(n):
        w[2,0,-4-2*j] = _rep('south')
        w[2,0,-5-2*j] = STONE
    ports['Loop'] = (2,-3-2*n,3+n,-1)
    lead = max(1, max(ports[name][2]+j+1-r[0][0] for name in ports for j,r in enumerate(tracks[name])))
    rows = {}
    for name,(x,z,base,sign) in ports.items():
        for j,r in enumerate(tracks[name]):
            row = z+2*j*sign
            if j:
                _put(w,(x,0,row-sign),_rep('north' if sign>0 else 'south'))
                _put(w,(x,0,row),STONE)
            w[x,0,row] = 'minecraft:'+COLORS[name]+'_concrete'
            lay(w,r,x,row,lead-base-j)
            rows[row] = name
    folded,_ = fold_rows(_support(w),width)
    return folded,lead,rows


def route_ring(w, level):
    # The north fan conductor drives a westbound downslope. Return on z=-4.
    y = level
    u = 1
    repeaters = 0
    while True:
        phase = (u-1)%12
        if phase == 0:
            _put(w,(-u,y,-2),_rep('east'))
            repeaters += 1
            if not y:
                break
        else:
            drop = phase > 1 and y > 0
            y -= drop
            east = 'up' if drop else 'side'
            _put(w,(-u,y,-2),f'minecraft:redstone_wire[east={east},west=side,north=none,south=none,power=0]')
        u += 1
    u += 1
    w[-u,0,-2] = w[-u,0,-4] = w[0,0,-4] = STONE
    w[-u,0,-3] = _rep('south')
    for a in range(1,u):
        if a%12 == 1 or a==u-1:
            w[-a,0,-4] = _rep('west')
            repeaters += 1
        else:
            w[-a,0,-4] = 'minecraft:redstone_wire[east=side,west=side,north=none,south=none,power=0]'
    for z in (-3,-2,-1):
        w[0,0,z] = _rep('north')
    return repeaters+5


def compile_native(path, width=52, period=128):
    song = pynbs.read(str(path))
    events = [(n.tick,n.instrument,n.key) for n in song.notes]
    if not events or width < 12 or (period is not None and period < 32):
        raise ValueError('expected notes, width >= 12 and period >= 32')
    top = {(0,0,0):STONE,(0,0,-1):_rep('south'),(0,0,-2):STONE}
    if period is None:
        score = {'Main':Counter(events)}
        main = balance(score['Main'])
        w,level,rows = {},0,{}
        lead = max(2, max(j//2+2-r[0][0] for j,r in enumerate(main)))
    else:
        score = split(events,period)
        if not any(score[name] for name in PORTS):
            raise ValueError('no repeated motif at selected period')
        tracks = {name:balance(s) if s else [] for name,s in score.items()}
        main = tracks['Main']
        w,base,rows = branch_layer(tracks,width,period)
        level = max(p[1] for p in w)+4
        ring_delay = route_ring(w,level)
        lead = base+ring_delay
    for j,r in enumerate(main):
        side = 1 if j%2 else -1
        branch = j//2+1
        z = 2*side*branch
        if branch>1 or side==1:
            _put(top,(0,0,z-side),_rep('north' if side>0 else 'south'))
            _put(top,(0,0,z),STONE)
        lay(top,r,0,z,lead-branch)
    top,_ = fold_rows(_support(top),width)
    for (x,y,z),state in top.items():
        _put(w,(x,y+level,z),state)
    from .phase20 import _central_launch
    launcher = {}
    notes = [p for p,v in w.items() if 'note_block[' in v]
    x = width//2+4
    h = min(max(y for _,y,_ in notes)//2-level, sum(1 for u in range(4,x-2) if (u-3)%12 not in (0,11)))
    h = max(h,0)
    _, entry = _central_launch(launcher,x,h,splitter=False)
    del launcher[2,0,0]
    for (a,b,c),state in launcher.items():
        _put(w,(a-2,b+level,c),state)
    _support(w)
    if any((a,b+1,c) in w for a,b,c in notes):
        raise ValueError('blocked note')
    if len(notes) != sum(s.total() for s in score.values()):
        raise ValueError('lost notes')
    ear = (x-1,h+level+1.12,0)
    def mirror(s):
        return s.replace('east','TMP').replace('west','east').replace('TMP','west')
    world = {(-a,b,c):mirror(s) for (a,b,c),s in w.items()}
    circuits = []
    if period:
        pattern = ''.join(name if score[name] else '-' for name in 'ABAB')
        if pattern != '----':
            circuits.append(pattern)
        if score['Loop']:
            circuits.append('Loop')
    return world, dict(lever=(2-x,h+level,0),level=level,rows=rows,period=period,
                       master_gt=entry+2*ring_delay if period else None,
                       ear=(1-x,h+level+1.12,0),
                       sound_lead_gt=entry+2*lead-1,width=width,blocks=len(w),
                       length=max(song.header.song_length,1+max(events)[0]),
                       tick_rate=2*song.header.tempo,notes=len(events),
                       banks={k:v.total() for k,v in score.items()},
                       circuit=' + '.join(circuits) or 'linear',
                       size=world_bounds(w)['size'],radius=round(max(dist(ear,p) for p in notes),3))


def select_native(path, widths=range(44,67,2), periods=(128,96,80,64,48,32)):
    """Rank motifs by saved boxes, then fit the placed rows to the listener."""
    raw = pynbs.read(str(path))
    events = [(n.tick,n.instrument,n.key) for n in raw.notes]
    if not events:
        raise ValueError('empty score')
    for t,i,k in events:
        if not (0 <= i < 16 and 33 <= k <= 57):
            raise ValueError(f'unsupported tone at tick {t}: {i}/{k}')
    candidates = []
    for period in periods:
        score = split(events,period)
        if score['Loop'] or (score['A'] and score['B']):
            candidates.append((sum(s.total() for s in score.values()),period))
    widths = tuple(widths)
    for _,period in sorted(candidates)+[(len(events),None)]:
        best = None
        for width in widths:
            try:
                world,m = compile_native(path,width,period)
            except ValueError as exc:
                if str(exc) == 'missing isolation delay':
                    continue
                raise
            cost = (m['radius'],m['blocks'])
            if best is None or cost < best[0]:
                best = cost,world,m
        if best and best[2]['radius'] < 46:
            return best[1:]
    raise ValueError('full song exceeds listening radius; no automatic clipping')
