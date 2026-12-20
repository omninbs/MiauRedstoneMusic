"""Compact horizontal serpentine pairs for the common LR input fan.

The local Rust +Z axis runs along X here. A width-five RowLayout shares two
border columns (pitch three). A turn can sink up to two notes on its stem,
otherwise a wire continues to the next joint without spending a tick.
After each pair use the bank's isolated glass riser instead of growing Z.
"""
from math import dist, prod

from .packed_main import _tracks
from .physical import STONE, _put, _rep, _support, _note
from .reference_main import _wire
from .stacked import _riser
from ..render import world_bounds


def _turn(w, x, y, z, side, wait, tones):
    """Consume a positive stem when it can sink the chord or buy a rest."""
    forward, back = ('south', 'north') if side > 0 else ('north', 'south')
    _put(w, (x, y, z), _wire('west', forward))
    _put(w, (x, y, z+side), _wire(back, forward))
    terminal = wait <= 4 and len(tones) <= 2
    stem = min(4, wait) if terminal or wait > 4 else 0
    if stem:
        _put(w, (x, y, z+2*side), _rep(back, stem))
        if not terminal:
            _put(w, (x, y, z+3*side), STONE)
    else:
        _put(w, (x, y, z+2*side), _wire(back, forward))
        _put(w, (x, y, z+3*side), _wire(back, 'west'))
    return stem


def _tight_riser(w, x, y, z):
    # Three up steps and one flat exit: the output must be back at x-1.
    # Glass admits the upward dust connection over the penultimate column.
    for dy,dx,up in ((0,1,'west'),(1,2,'west'),(2,3,'east'),(3,2,None),(3,1,None)):
        _put(w,(x-dx,y+dy-1,z),'minecraft:glass')
        _put(w,(x-dx,y+dy,z),_wire('east','west',up=up))


def build_main(events, width, lead=None, *, sites=None, layer_pitch=4, tracks=None,
               fold_wait=0, narrow=False, _tall=()):
    """Emit Compact with the same launch point, lead and site map as Conveyor."""
    if type(width) is not int or width < 8:
        raise ValueError('width must be at least 8')
    if layer_pitch not in (3,4):
        raise ValueError('layer pitch must be 3 or 4')
    if tracks is None:
        tracks = _tracks(events, 2*width)
    from collections import defaultdict
    groups = defaultdict(list)
    if fold_wait:
        from .reference_main import _loop, _plan
    narrow = narrow and not fold_wait and len(tracks)==1 and all(len(c)<=2 for _,c in tracks[0])
    reserved = set()
    folds = saved = 0
    swapped = moved = 0
    required = max((3*(i//2)+3-row[0][0] for i,row in enumerate(tracks)), default=0)
    if lead is None:
        lead = max(2, required)
    if type(lead) is not int or lead < max(0, required):
        raise ValueError('missing isolation delay')
    w = {(0,0,0):STONE, (0,0,-1):_rep('south'), (0,0,-2):STONE}
    points = []
    sizes = [0]*4
    turns = sinks = rises = 0
    for i, row in enumerate(tracks):
        side = 1 if i%2 else -1
        z = side*(4+6*(i//2))
        direction = 'north' if side > 0 else 'south'
        for q in range(abs(z)-(4 if i<2 else 6)+2, abs(z)+1, 2):
            if (0,0,q*side) not in w:
                _put(w, (0,0,(q-1)*side), _rep(direction))
                _put(w, (0,0,q*side), STONE)
        last = abs(z)//2 - lead
        x, y, sign = 1, 0, 1
        level = 0
        for tick, tones in row:
            wait = tick-last
            while wait:
                room = width-x+1 if sign > 0 else x-3
                if room == 0 or (room == 1 and wait <= 4):
                    if sign > 0:
                        if narrow:
                            forward,back = ('south','north') if side>0 else ('north','south')
                            _put(w,(x,y,z),_wire('west',forward))
                            _put(w,(x,y,z+side),_wire(back,forward))
                            _put(w,(x,y,z+2*side),_wire(back,'west'))
                            z += side*2
                        else:
                            wait -= _turn(w, x, y, z, side, wait, tones)
                            z += side*3
                        turns += 1
                        if not wait:
                            sinks += 1
                            sign = -1
                            break
                        x -= 1
                    else:
                        level += 1
                        if layer_pitch == 3 and (i,level) not in _tall:
                            _tight_riser(w, x+1, y, z)
                            y += 3
                        else:
                            _riser(w, x+1, y, z, -1)
                            y += 4
                        x += 1
                        side = -side
                        rises += 1
                    sign = -sign
                    continue
                # Fold long rests into the two spare note slots. Keep both
                # riser ends clear, and isolate adjacent dust envelopes even
                # on the mirrored return and across neighbouring tracks.
                if fold_wait and wait >= fold_wait and 6 <= x <= width-4:
                    room_left = width-3-x if sign>0 else x-5
                    plan = _plan(wait,room_left)
                    if plan and 'repeater[' in w.get((x-sign,y,z),''):
                        length, ticks = plan
                        if not any((x+sign*j,y,z+dz) in reserved
                                   for j in range(-1,length+3) for dz in (-3,3)):
                            _loop(w,x,y,z,sign,side,length,ticks)
                            reserved.update((x+sign*j,y,z) for j in range(length+2))
                            saved += (wait+3)//4-(wait-ticks+3)//4-length-2
                            folds += 1
                            x += sign*(length+2)
                            wait -= ticks
                            continue
                delay = min(4, wait)
                _put(w, (x,y,z), _rep('west' if sign > 0 else 'east', delay))
                x += sign
                wait -= delay
            # Keep the inside of a narrow U free of co-powered notes.
            slots = (0, -side if sign>0 else side) if narrow else (0,side,-side)
            for dz,tone in zip(slots, tones):
                groups[tick].append([(x,y,z+dz),tone,i,level])
            sizes[len(tones)] += 1
            x += sign
            last = tick
    # The third block below a sand note must not be another note. Assign
    # after routing so all co-timed lanes, including later ones, are known.
    occupied = {pos for group in groups.values() for pos,_,_,_ in group}
    def clear(slot):
        (x,y,z) = slot[0]
        return (x,y-3,z) not in occupied and (x,y-2,z) not in w
    extra = set()
    for tick,group in groups.items():
        for slot in group:
            if slot[1][0] != 3 or clear(slot):
                continue
            targets = [p for p in group if p[1][0]!=3 and clear(p)]
            if not targets:
                extra.add(tuple(slot[2:]))
                continue
            other = min(targets,key=lambda p:p[2]!=slot[2])
            swapped += other[2]==slot[2]
            moved += other[2]!=slot[2]
            slot[1],other[1]=other[1],slot[1]
    if extra:
        if layer_pitch!=3 or not extra.difference(_tall):
            raise ValueError('sand support collision')
        return build_main(events,width,lead,sites=sites,layer_pitch=3,tracks=tracks,
                          fold_wait=fold_wait,narrow=narrow,_tall=set(_tall)|extra)
    for tick,group in groups.items():
        for pos,tone,_,_ in group:
            _note(w,pos,tone)
            points.append([*pos,[tick]])
    _support(w)
    if any((x,y+1,z) in w for x,y,z,_ in points):
        raise ValueError('blocked note')
    size = world_bounds(w)['size']
    x = width//2+4
    steps = sum((u-3)%12 not in (0,11) for u in range(4,x-2))
    ear = (x-1,min(max((p[1] for p in points),default=0)//2,steps)+1.12,0)
    if sites is not None:
        sites.extend(points)
    stats = dict(layout='compact',pitch=2 if narrow else 3,rows=len(tracks),size=size,volume=prod(size),
                 blocks=len(w),width=width,turns=turns+rises,notes=len(points),
                 singles=sizes[1],doubles=sizes[2],triples=sizes[3],
                 compact_turns=turns,compact_sinks=sinks,risers=rises,
                 tight=rises-len(_tall) if layer_pitch==3 else 0,
                 raised=len(_tall),sand_swaps=swapped,sand_moves=moved,
                 conveyor_loops=folds,saved_slices=saved,
                 radius=round(max((dist(ear,p[:3]) for p in points),default=0),3))
    return w,lead,stats
