"""Lower existing Gray-controlled attacks to shared finite sustain loops."""
from collections import Counter, defaultdict
from itertools import combinations
from math import dist
from .chord_loop import chord_loop
from .physical import _bulb, _comp, _rep, STONE
from .loop import _dust


def runs(attacks):
    """Partition by tone and copy rank, independent of NBS layer changes."""
    by_start = defaultdict(list)
    for (tick,tone),count in sorted(attacks.items()):
        for copy in range(attacks.get((tick-1,tone),0),count):
            end = tick+1
            while attacks.get((end,tone),0)>copy:
                end += 1
            by_start[tick,end-tick].append((tone,copy))
    return by_start


def straight(world,p,*,bidirectional=False):
    x,y,z = p
    return any(all('repeater[' in s and 'facing='+face in s
                   for s in (world.get((x+h,y,z),'') for h in (-1,1)))
               for face in (('east','west') if bidirectional else ('east',)))


def drop(world, tap, side, steps, tones, length, *, tight_lock=False):
    """Branch from a westbound rail. Move its note sideways, read a bulb
    under the new conductor, and detect both comparator transitions below."""
    x,y,z = tap
    moved = (x,y,z-side)
    under = (x,y-1,z)
    ox,oz = x+2,z+2*side
    origin = (ox,y-3,oz+steps+1)
    cell,phases,lead = chord_loop(tones,length,tight_lock=tight_lock)
    def translate(p):
        return tuple(a+b for a,b in zip(origin,p))
    add = {translate(p):s for p,s in cell.items()}
    feeder = {moved:world[tap],(x,y-1,z-side):world[under],
              (x,y-1,z+side):_comp('north' if side>0 else 'south'),
              (x,y-1,z+2*side):STONE,
              (x,y-2,z+2*side):_dust(),
              (x,y-3,z+2*side):STONE,
              (x,y-2,z+side):STONE,
              (x+1,y-2,oz):'minecraft:observer[facing=west,powered=false]',
              (ox,y-2,oz):STONE,
              (ox,y-3,oz):_dust(north='side',south='side'),
              (ox,y-4,oz):STONE}
    for j in range(1,steps+1):
        feeder[ox,y-3,oz+j] = _rep('north')
        feeder[ox,y-4,oz+j] = STONE
    if add.keys() & feeder.keys():
        return
    add.update(feeder)
    notes = [[translate(p) for p in phase] for phase in phases]
    clear = {(a,b+1,c) for phase in notes+[[moved]] for a,b,c in phase}
    if (clear & add.keys() or clear & world.keys() or add.keys() & world.keys()
            or any('note_block' in world.get((a,b-1,c),'') for a,b,c in add)):
        return
    add[tap] = STONE
    add[under] = _bulb(False)
    return add,notes,moved,lead+2+steps


def groups(attacks):
    """Compile individual tones, pairs, and a full ribbon without a powerset."""
    for (start,length),parts in runs(attacks).items():
        if length<5:
            continue
        for n in (1,2):
            for subset in combinations(parts,n):
                yield start,length,subset
        if 2<len(parts)<=26 and length%2:
            yield start,length,parts


def proposals(world,sites,calls,tones_by_pos,ear,*,include_costly=False,
              bidirectional=False,tight_lock=False):
    """Enumerate feasible taps for each exact simultaneous sustain group."""
    slots = defaultdict(list)
    onset = {}
    for a,b,c,times in sites:
        if [u-times[0] for u in times]!=calls:
            continue
        p = a,b,c
        slots[times[0],tones_by_pos[p]].append(p)
        onset[p] = times[0]
    rail = {p for ps in slots.values() for p in ps if straight(world,p,bidirectional=bidirectional)}
    for ps in slots.values():
        ps.sort(key=lambda p:(p in rail,p))
    attacks = Counter({k:len(v) for k,v in slots.items()})
    for start,length,parts in groups(attacks):
        if len(calls)>1 and length+6>min(b-a for a,b in zip(calls,calls[1:])):
            continue
        tones = [tone for tone,copy in parts]
        removed = {slots[t,tone][copy] for tone,copy in parts for t in range(start,start+length)}
        # Only detach side notes from known rails. Keep all through conductors.
        def side_note(x,y,z):
            return any((x,y,z+h) in rail for h in (-1,1))
        if any((p not in rail and not side_note(*p)) or tones_by_pos[p][0]==3
               for p in removed):
            continue
        for tap in sorted(rail-removed):
            x,y,z = tap
            if tones_by_pos[tap][0]==3:
                continue
            t = onset[tap]
            steps = start-t-2-int(len(parts)<=2)
            # At least one repeater must strongly power the input conductor.
            if not 1<=steps<=3:
                continue
            for side in (-1,1):
                result = drop(world,tap,side,steps,tones,length,tight_lock=tight_lock)
                if not result:
                    continue
                add,notes,moved,delay = result
                if t+delay!=start or max(dist(ear,p) for ps in notes+[[moved]] for p in ps)>=46:
                    continue
                delete = {(a,b-1,c) for a,b,c in removed} | (removed-rail)
                add.update({p:STONE for p in removed & rail})
                saving = len(delete)-sum(p not in world for p in add)
                if saving<=0 and not include_costly:
                    continue
                new = [[*p,[u+v for u in calls for v in range(start+i,start+length,2)]]
                       for i,phase in enumerate(notes) for p in phase]
                yield dict(start=start,length=length,tones=tones,tap=tap,moved=moved,
                           add=add,delete=delete,remove_sites=removed,new_sites=new,
                           saved_blocks=saving,saved_boxes=len(removed)-len(new),
                           repeaters=sum('repeater[' in s for s in add.values()))
