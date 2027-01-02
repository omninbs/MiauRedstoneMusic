"""Fold boundary turns in place without shifting notes, launchers or endpoints."""
from .fork_sustain import _delay
from .loop import _dust
from .physical import DIRECTIONS, STONE, _rep
from ..render import world_bounds

GLASS = 'minecraft:glass'


def _at(origin, inward, side):
    x,y,z = origin
    def point(u,h=0,v=0):
        return x+u*inward[0]+v*side[0], y+h, z+u*inward[1]+v*side[1]
    return point


def _wire(w,p):
    return 'redstone_wire[' in w.get(p,'') and 'power=0' in w[p]


def _name(axis):
    return DIRECTIONS[-axis[0],-axis[1]]


def _double(w,origin,inward,side):
    # Three rises from a horizontal input to an output directly above it.
    # Turn the entire zigzag through 90 degrees around the input column.
    p = _at(origin,inward,side)
    path = [p(2,-2),p(1,-1),origin,p(1,1),p(2,1)]
    if any(not _wire(w,(x,y,z)) or w.get((x,y-1,z))!=GLASS for x,y,z in path):
        return
    if not (_delay(w,p(3,-2),_name(inward)) and _delay(w,p(3,1),DIRECTIONS[inward])):
        return
    if any(p(u,h,v) in w for u,v in ((1,1),(2,1),(3,1),(1,2),(2,2),(3,2),(2,3))
           for h in range(-3,3)):
        return
    if any(p(u,h,-1) in w for u in range(3) for h in range(-2,2)):
        return
    if any(p(0,h,1) in w for h in range(-1,2)):
        return
    remove = {q for x,y,z in path[1:-1] for q in ((x,y,z),(x,y-1,z))}
    across,back = _name(side),DIRECTIONS[side]
    add = {path[0]:_dust(**{_name(inward):'side',across:'up'}),
           p(2,-1,1):_dust(**{back:'side',across:'up'}),
           p(2,0,2):_dust(**{back:'up',across:'side'}),
           p(2,1,1):_dust(**{back:'side',across:'side'}),
           path[-1]:_dust(**{_name(inward):'side',across:'side'})}
    for h,v in ((-1,1),(0,2),(1,1)):
        add[p(2,h-1,v)] = GLASS
    return remove,add,'double'


def _step(w,origin,inward,side):
    # A glass zigzag doubles back above itself. Swing the middle step
    # sideways, keeping a one-block rise and the upper/lower endpoints.
    full = _double(w,origin,inward,side)
    if full:
        return full
    p = _at(origin,inward,side)
    for u,h in ((0,0),(1,-1),(1,1)):
        if not _wire(w,p(u,h)) or w.get(p(u,h-1))!=GLASS:
            return
    if not (_wire(w,p(2,1)) and _wire(w,p(2,-2))):
        return
    if any(p(u,h,v) in w for u,v in ((0,1),(1,1),(2,1),(1,2))
           for h in range(-2,2)):
        return
    if any(p(0,0,v) in w or p(1,1,v) in w or p(1,-1,v) in w for v in (-1,1)):
        return
    back = DIRECTIONS[side]
    along = _name(inward)
    across = _name(side)
    add = {p(1,-1,1):GLASS,p(1,0,1):_dust(**{back:'up',across:'side'}),
           p(1,-1):_dust(**{along:'side',across:'up'}),
           p(1,1):_dust(**{along:'side',across:'side'})}
    return {origin,p(0,-1)},add,'glass'


def _turn(w,origin,inward,side):
    # Take the branch straight off the final glass step and redistribute
    # the omitted diode delays over the surviving path.
    p = _at(origin,inward,side)
    if not _wire(w,p(2)) or w.get(p(2,-1))!=GLASS or not _wire(w,p(3,-1)):
        return
    if any(w.get(q)!=STONE for q in (origin,p(0,0,2),p(2,0,2),p(4,0,2),p(6,0,2))):
        return
    face = DIRECTIONS[inward]
    turn = DIRECTIONS[side]
    line = [(p(1),_name(inward)),(p(0,0,1),turn)]
    line.extend((p(i,0,2),face) for i in (1,3,5,7))
    delays = [_delay(w,q,f) for q,f in line]
    if not all(delays) or sum(delays)>16:
        return
    if any(w.get((x,y-1,z))!=STONE for (x,y,z),_ in line):
        return
    if any(p(2,h,1) in w for h in (-2,-1,0,1)):
        return
    if any(p(u,h,v) in w for u in range(2) for h in (-1,0,1) for v in (-1,3)):
        return
    if any(p(u,0,1) in w for u in (1,3)):
        return
    remove = {origin,p(0,0,2)}
    for (x,y,z),_ in line[:3]:
        remove.update(((x,y,z),(x,y-1,z)))
    add = {p(2):_dust(**{_name(inward):'side',_name(side):'side'}),p(2,-1,1):STONE}
    base,spare = divmod(sum(delays),4)
    for i,(q,f) in enumerate([(p(2,0,1),turn)]+line[3:]):
        add[q] = _rep(f,base+int(i<spare))
    return remove,add,'turn'


def fold_edge(world,inward):
    """Return an all-or-nothing edit. Every block on the face must move."""
    dx,dz = inward
    edge = min(x*dx+z*dz for x,y,z in world)
    face = sorted(p for p in world if p[0]*dx+p[2]*dz==edge)
    if not all(world[q] in (GLASS,STONE) or _wire(world,q) or 'repeater[' in world[q]
               for q in face):
        return
    trial = world.copy()
    edits = []
    for origin in face:
        if origin not in trial:
            continue
        method = _step if _wire(trial,origin) else _turn if trial[origin]==STONE else None
        if not method:
            continue
        for side in ((-dz,dx),(dz,-dx)):
            result = method(trial,origin,inward,side)
            if result:
                remove,add,kind = result
                for q in remove:
                    del trial[q]
                trial.update(add)
                edits.append(dict(kind=kind,origin=origin,side=side))
                break
    if trial.keys().isdisjoint(face) and len(trial)<=len(world):
        return trial,edits


def compact(world):
    """Try each horizontal face and retain only complete volume reductions."""
    history = []
    while True:
        choices = []
        bounds = world_bounds(world)
        for axis in DIRECTIONS:
            option = fold_edge(world,axis)
            if option:
                trial,edits = option
                after = world_bounds(trial)
                if (all(a<=b for a,b in zip(after['size'],bounds['size'])) and
                        all('note_block' not in world.get((x,y-1,z),'')
                            for x,y,z in trial.keys()-world.keys())):
                    choices.append((after['volume'],len(trial),axis,trial,edits))
        if not choices:
            return history
        volume,_,axis,trial,edits = min(choices)
        if volume>=bounds['volume']:
            return history
        history.append(dict(inward=axis,edits=edits,volume=volume))
        world.clear()
        world.update(trial)
