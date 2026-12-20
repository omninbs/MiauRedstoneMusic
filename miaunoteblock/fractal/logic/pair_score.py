"""Two-pass LR: infer the period and emit alternating cells in the shared line."""
from collections import Counter
from math import dist
from .frequent import roll
from .fork_cell import cell
from .physical import STONE, _note, _put, _rep, _support
from .program import _line
from .tree_select import X, _fold
from ..render import world_bounds


def split(score, gap):
    rows = roll(score)
    events = []
    shared = 0
    for t in sorted({t % gap for t in rows}):
        a, b = rows[t], rows[t+gap]
        if a == b and a.total() <= 3:
            events.append((t, sorted(a.elements()), None))
            shared += a.total()
        elif a.total() == b.total() == 1:
            events.append((t, None, (next(iter(a)), next(iter(b)))))
        else:
            raise ValueError('unmatched chord')
    if not shared:
        raise ValueError('no shared attacks')
    return events


def build_pair(score, length, gap):
    if not score or gap < 32 or min(score)[0] < 0 or max(score)[0] >= 2*gap:
        raise ValueError('outside two passes')
    events = split(score, gap)
    # The direct path stretches the launch pulse to two rt. The second
    # arrival traverses the same output isolator exactly gap rt later.
    w = {(X-2,0,0): 'minecraft:lever[face=wall,facing=west,powered=false]',
         (X-1,0,0): 'minecraft:observer[facing=west,powered=false]',
         (X,0,0): STONE, (X,0,1): _rep('north',2), (X,0,2): STONE}
    _fold(w,0,2,gap+2,1,1)
    for z in range(3,8):
        _put(w,(X,0,z),_rep('north'))
    _put(w,(X,0,8),STONE)
    lead = 17
    x, last = X+1, 7-lead
    sites, bulbs, forks = [], [], []
    common = [t for t,chord,_ in events if chord]
    for t, chord, change in events:
        wait = t-last-(7 if change else 0)
        if wait < 1:
            raise ValueError('fork timing clearance')
        x = _line(w,x,8,wait)
        if chord:
            for dz,tone in zip((0,1,-1),chord):
                _note(w,(x,0,8+dz),tone)
                sites.append([x,0,8+dz,[t,t+gap]])
            x += 1
            last = t
            continue
        blocks, info = cell(*change)
        for (u,y,z),state in blocks.items():
            _put(w,(x+u,y,8+z),state)
        for port,tick in [('a_pos',t),('b_pos',t+gap)]:
            u,y,z = info[port]
            sites.append([x+u,y,8+z,[tick]])
        bulbs.append([x+1,0,8,[[2+2*(lead+t-7+d), d==0] for d in (0,gap)]])
        position = 'front' if t<common[0] else 'rear' if t>common[-1] else 'middle'
        forks.append(dict(tick=t,position=position,tones=change))
        x += info['width']+1
        last = t+info['delay']-info['a_rt']
    _support(w)
    bounds = world_bounds(w)
    ear = ((min(p[0] for p in sites)+max(p[0] for p in sites))/2,1.12,8)
    radius = max(dist(ear,p[:3]) for p in sites)
    if radius >= 45.8 or any((x,y+1,z) in w for x,y,z,_ in sites):
        raise ValueError('pair clearance')
    return w, dict(circuit='dense-pair',period=gap,length=length,notes=score.total(),
                   lever=(X-2,0,0),ear=ear,radius=radius,sound_lead_gt=1+2*lead,
                   sites=sites,bulbs=bulbs,forks=forks,blocks=len(w),
                   size=bounds['size'],volume=bounds['volume'])


def select_pair(score, length):
    # In a complete two-pass score the first attack in each half fixes the
    # period; trailing silence need not be the same as the leading rest.
    ticks = sorted({t for t,i,k in score})
    if not ticks or len(ticks)%2:
        raise ValueError('expected two aligned phrases')
    mid = len(ticks)//2
    gap = ticks[mid]-ticks[0]
    if any(b-a != gap for a,b in zip(ticks,ticks[mid:])):
        raise ValueError('unequal attack grids')
    return build_pair(score,length,gap)
