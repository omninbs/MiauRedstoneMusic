"""nbs-fractal conveyor.rs: non-strict 4rt slices, merged with the LR launch.

The Rust forward, reverse, forward wait path is mapped from local Z to world X.
Keep the existing bank's three-wide track planner, vertical glass turns and fan.
No loop is a feedback edge. Input and output are isolated by inline diodes.
"""
from math import prod, dist
from .packed_main import _tracks
from .physical import _rep, _put, _support, _note, STONE
from .stacked import _riser
from ..render import world_bounds


def _allocate_loop(length, delay):
    """allocate_loop with coarse=4 and strict=false; zero denotes straight dust."""
    if length < 4 or length % 2 or not 2*length-2 <= delay <= 4*(3*length-4):
        raise ValueError('conveyor loop budget')
    middle = [1]*(length-2)
    entry = [1-(i%2) for i in range(length-1)]
    exit_lane = entry.copy()
    rem = delay-(2*length-2)
    for lane, start, step in ((middle,0,1),(entry,0,2),(exit_lane,0,2),
                              (entry,1,2),(exit_lane,1,2)):
        for i in range(start,len(lane),step):
            add = min(rem,4-lane[i])
            lane[i] += add
            rem -= add
    return entry, middle, exit_lane


def _plan(wait, room):
    # Reserve a final diode so the three-slot sink always sees strong power.
    # A ramp pair takes two slices. Only fold if shorter than a straight wait.
    limit = (room-3)//2*2
    if limit < 4 or wait <= 25:
        return None
    length = min(limit, max(4, 2*((wait-1+16+23)//24)))
    delay = min(wait-1,4*(3*length-4))
    if delay < 2*length-2 or length+2+(wait-delay+3)//4 >= (wait+3)//4:
        return None
    return length,delay


def _wire(*sides, up=None):
    states = [f'{s}=' + ('up' if s==up else 'side' if s in sides else 'none')
              for s in ('east','north','south','west')]
    return 'minecraft:redstone_wire['+','.join(states)+',power=0]'


def _loop(w,x,y,z,sign,side,length,delay):
    """Ramp, near LoopTurn, LoopMid slices, far LoopTurn, raised Ramp."""
    entry,center,exit_lane = _allocate_loop(length,delay)
    forward,back = ('east','west') if sign>0 else ('west','east')
    inside,outside = ('north','south') if side>0 else ('south','north')
    def put(i,lane,state,h=0):
        _put(w,(x+sign*i,y+h,z+lane*side),state)
    def diode(i,lane,d):
        put(i,lane,_rep(back,d) if d else _wire(forward,back))
    put(0,0,STONE)
    put(0,1,_wire(forward,back))
    put(1,-1,_wire(forward,outside))
    put(1,0,'minecraft:target[power=0]')
    diode(1,1,entry[0])
    for j in range(length-2):
        diode(j+2,1,entry[j+1])
        put(j+2,0,_rep(forward,center[-1-j]))
        diode(j+2,-1,exit_lane[j])
    put(length,1,_wire(back,inside))
    put(length,0,'minecraft:target[power=0]')
    diode(length,-1,exit_lane[-1])
    put(length+1,-1,_wire(back,up=outside))
    put(length+1,0,STONE)
    put(length+1,0,_wire(inside,outside),1)


def build_main(events, width, lead=None, *, sites=None, layout='conveyor'):
    """Emit Conveyor (default) or Compact at the same LR launch point."""
    if layout == 'compact':
        from .compact_main import build_main as compact
        return compact(events, width, lead, sites=sites)
    if layout != 'conveyor':
        raise ValueError(f'unknown main layout: {layout}')
    if type(width) is not int or width<8:
        raise ValueError('width must be at least 8')
    rows = _tracks(events,width)
    required = max((2*(i//2+1)+1-r[0][0] for i,r in enumerate(rows)),default=0)
    if lead is None:
        lead = max(2,required)
    if type(lead) is not int or lead<max(0,required):
        raise ValueError('missing isolation delay')
    w = {(0,0,0):STONE,(0,0,-1):_rep('south'),(0,0,-2):STONE}
    points = []
    sizes = [0]*4
    turns = folds = saved = 0
    # Adjacent rows have no spacer. Two outer wires must never join across
    # envelopes. Reserve their X intervals and leave a one-block clearance.
    occupied = set()
    for i,row in enumerate(rows):
        side = 1 if i%2 else -1
        z = side*(4+3*(i//2))
        direction = 'north' if side>0 else 'south'
        if i==1:
            _put(w,(0,0,1),_rep(direction)); _put(w,(0,0,2),STONE)
        if i>=2:
            _put(w,(0,0,z-2*side),_rep(direction))
        _put(w,(0,0,z-side),_rep(direction)); _put(w,(0,0,z),STONE)
        last = 2*(i//2+1)-lead
        x,y,sign,room = 1,0,1,width
        def turn():
            nonlocal x,y,sign,room,turns
            x -= sign
            _riser(w,x,y,z,sign)
            y += 4
            sign = -sign
            room = width-x+1 if sign>0 else x
            turns += 1
        for tick,tones in row:
            wait = tick-last
            after_rep = False
            while wait:
                if not room or (room==1 and wait<=4):
                    turn()
                    after_rep = False
                plan = _plan(wait,room) if after_rep else None
                if plan:
                    length,delay = plan
                    interval = range(-1,length+3)
                    if not any((x+sign*j,y,z-3*side) in occupied for j in interval):
                        _loop(w,x,y,z,sign,side if x%2 else -side,length,delay)
                        occupied.update((x+sign*j,y,z) for j in range(length+2))
                        saved += (wait+3)//4-(wait-delay+3)//4-length-2
                        folds += 1
                        x += sign*(length+2); room -= length+2
                        wait -= delay
                        after_rep = False
                        continue
                d = min(wait,4)
                _put(w,(x,y,z),_rep('west' if sign>0 else 'east',d))
                x += sign; room -= 1; wait -= d
                after_rep = True
            for dz,tone in zip((0,-side,side),tones):
                _note(w,(x,y,z+dz),tone)
                points.append([x,y,z+dz,[tick]])
            sizes[len(tones)] += 1
            x += sign; room -= 1; last = tick
    _support(w)
    if any((x,y+1,z) in w for x,y,z,_ in points):
        raise ValueError('blocked note')
    if sites is not None:
        sites.extend(points)
    size = world_bounds(w)['size']
    x = width//2+4
    steps = sum((u-3)%12 not in (0,11) for u in range(4,x-2))
    ear = (x-1,min(max((p[1] for p in points),default=0)//2,steps)+1.12,0)
    stats = dict(layout='conveyor',pitch=3,rows=len(rows),size=size,volume=prod(size),
                 blocks=len(w),width=width,turns=turns,notes=len(points),
                 singles=sizes[1],doubles=sizes[2],triples=sizes[3],
                 conveyor_loops=folds,saved_slices=saved,
                 radius=round(max((dist(ear,p[:3]) for p in points),default=0),3))
    return w,lead,stats
