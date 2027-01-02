"""Reuse selected co-sounding tones under an existing Gray-controlled split."""
from collections import Counter, defaultdict
from itertools import combinations
from math import dist

from .chord_loop import chord_loop
from .loop import _dust
from .physical import STONE, _bulb, _comp, _rep, _support
from .sustain_reuse import runs


def paired_runs(attacks):
    """Group by content and copy, retaining the unmatched tails on their rails."""
    by_tick = defaultdict(dict)
    for (tick,length),parts in runs(attacks).items():
        for item in parts:
            by_tick[tick][item] = length
    occurrences = defaultdict(list)
    for tick,parts in sorted(by_tick.items()):
        for pair in combinations(sorted(parts),2):
            occurrences[pair].append((tick,min(parts[p] for p in pair)))
    for pair,entries in occurrences.items():
        for i,(t,n) in enumerate(entries):
            if n>=5:
                yield pair,(t,),n
            for u,k in entries[i+1:]:
                length = min(n,k)
                if length>=5:
                    yield pair,(t,u),length


def fork_cell(tones,length,gap=None):
    """Local origin at the fork. Read the bulb below it, never the note tops."""
    repeat = gap is not None
    # A second pulse enters from the free side, opposite the stop line.
    if repeat and (length%2 or not length+6<=gap<=17):
        raise ValueError('replay conflicts with the stop or exceeds the delay line')
    cell,phases,lead = chord_loop(tones,length,tight_lock=repeat)
    if lead!=1:
        raise ValueError('requires a direct chord pair')
    w = {(0,-1,0):_bulb(False),(1,-1,0):_comp('west'),(2,-1,0):STONE,
         (2,-2,0):_dust(),(3,-2,0):'minecraft:observer[facing=west,powered=false]',
         (4,-2,0):STONE,(4,-3,0):_dust(north='side',south='side'),(4,-3,1):_rep('north')}
    if repeat:
        # First path takes one diode from the split. Second path takes
        # gap-1 in four diodes, then a comparator and an observer.
        spare = gap-5
        w[4,-3,2] = STONE
        w[4,-3,3] = _rep('north')
        for x,z,side in [(3,2,'east'),(2,2,'east'),(1,2,'east'),(0,3,'north')]:
            extra = min(spare,3)
            w[x,-3,z] = _rep(side,1+extra)
            spare -= extra
        w[0,-3,2] = STONE
        w[0,-3,4] = _bulb(False)
        w[1,-3,4] = _comp('west')
        w[2,-3,4] = _dust(east='side',west='side')
        w[3,-3,4] = 'minecraft:observer[facing=west,powered=false]'
    _support(w)

    def transform(p):
        x,y,z = p
        return (4-x if repeat else 4+x,y-3,z+(4 if repeat else 2))

    for p,s in cell.items():
        if repeat:
            s = s.replace('west','TEMP').replace('east','west').replace('TEMP','east')
        q = transform(p)
        if q in w:
            raise ValueError('overlapping return')
        w[q] = s
    return w,[[transform(p) for p in ps] for ps in phases],4+int(repeat)


def _delay(w,p,face):
    s = w.get(p,'')
    if 'repeater[' in s and 'facing='+face in s and 'locked=false' in s:
        return int(s.split('delay=')[1][0])
    return 0


def _forks(w,onset):
    for (u,y,z),t in onset.items():
        x = u+2
        if w.get((x,y,z))!=STONE:
            continue
        arm = (x-1,y,z)
        delay = _delay(w,arm,'west')
        if not delay:
            continue
        changes = []
        for side in (-1,1):
            a,b = (x,y,z+side),(x+1,y,z+2*side)
            turn = _delay(w,a,'south' if side<0 else 'north')
            last = _delay(w,b,'west')
            end = (x+2,y,z+2*side)
            if (not turn or not last or w.get((x,y,z+2*side))!=STONE or
                    onset.get(end)!=t+delay+turn+last):
                break
            changes.append((b,last))
        else:
            yield (x,y,z),t,arm,delay,changes


def _rail(w,p):
    x,y,z = p
    return any(_delay(w,(x-1,y,z),face) and _delay(w,(x+1,y,z),face)
               for face in ('east','west'))


def candidates(world,sites,calls,by,ear):
    """Enumerate non-destructive alternatives on the same voice and timing plane."""
    onset = {(x,y,z):ts[0] for x,y,z,ts in sites if [t-ts[0] for t in ts]==calls}
    rails = {p for p in onset if _rail(world,p)}
    slots = defaultdict(list)
    for p,t in onset.items():
        slots[t,by[p]].append(p)
    for ps in slots.values():
        ps.sort(key=lambda p:(p in rails,p))
    attacks = Counter({k:len(ps) for k,ps in slots.items()})
    forks = list(_forks(world,onset))
    if not forks or len(calls)<2 or len(calls)%2:
        return
    for pair,starts,length in paired_runs(attacks):
        tones = [tone for tone,_ in pair]
        if any(i==3 for i,k in tones):
            continue
        gap = starts[-1]-starts[0]
        if gap+length+6>min(b-a for a,b in zip(calls,calls[1:])):
            continue
        for tap,t,arm,delay,changes in forks:
            wait = starts[0]-t-4-int(bool(gap))
            if not 1<=wait<=delay or any(old+delay-wait>4 for _,old in changes):
                continue
            try:
                cell,phases,lead = fork_cell(tones,length,gap or None)
            except ValueError:
                continue
            if t+wait+lead!=starts[0]:
                continue
            def shift(p):
                return tuple(a+b for a,b in zip(p,tap))
            add = {shift(p):s for p,s in cell.items()}
            if add.keys() & world.keys() or any((x,y-1,z) in by for x,y,z in add):
                continue
            add[arm] = _rep('west',wait)
            for p,old in changes:
                add[p] = _rep('west',old+delay-wait)
            removed = {slots[u+k,tone][copy] for tone,copy in pair
                       for u in starts for k in range(length)}
            if any(not any((x,y,z+h) in rails for h in (-1,1))
                   for x,y,z in removed-rails):
                continue
            delete = {(x,y-1,z) for x,y,z in removed} | (removed-rails)
            if not delete<=world.keys():
                continue
            add.update({p:STONE for p in removed&rails})
            new = [[*shift(p),[t0+u+k for t0 in calls for u in starts
                               for k in range(i,length,2)]]
                   for i,ps in enumerate(phases) for p in ps]
            if any((x,y+1,z) in world or (x,y+1,z) in add or dist(ear,(x,y,z))>=46
                   for x,y,z,ts in new):
                continue
            yield dict(tap=tap,starts=starts,length=length,tones=tones,add=add,
                       remove_sites=removed,delete=delete,new_sites=new,
                       saved_boxes=len(removed)-len(new),
                       saved_blocks=len(delete)-len(add.keys()-world.keys()),
                       repeaters=sum('repeater[' in s and p not in world for p,s in add.items()))


def recenter(world,sites,by,level,ear):
    """Replace a vacant through stone with a remaining simultaneous side note."""
    rows = {tuple(r[:3]):r for r in sites}
    moves = []
    for x,y,z in sorted(world):
        p = x,y,z
        if (y!=level or world.get(p)!=STONE or (x,y-1,z) in world or (x,y+1,z) in world
                or dist(ear,p)>=46 or not _rail(world,p)):
            continue
        for h in (-1,1):
            q = x,y,z+h
            if q not in rows or q not in by or by[q][0]==3 or (x,y-1,z+h) not in world:
                continue
            world[p] = world.pop(q)
            world[x,y-1,z] = world.pop((x,y-1,z+h))
            row = rows.pop(q)
            row[:3] = p
            moves.append((q,p))
            break
    return moves
