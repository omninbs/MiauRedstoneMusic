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


def _turn(w, x, y, z, side, wait, tones, *, dust_only=False):
    """Consume a positive stem when it can sink the chord or buy a rest."""
    forward, back = ('south', 'north') if side > 0 else ('north', 'south')
    _put(w, (x, y, z), _wire('west', forward))
    _put(w, (x, y, z+side), _wire(back, forward))
    terminal = wait <= 4 and len(tones) <= 2
    stem = 0 if dust_only else (min(4, wait) if terminal or wait > 4 else 0)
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


def _pickup(tracks, lead, width, fan):
    """Use a single stem until the first fork that needs more than three slots.

    Keep at least one joint on each outgoing rail and budget its isolation
    diode. A late chord can also share just the silent part of its approach.
    """
    if len(tracks)<2:
        return [],0
    pos = [0]*len(tracks)
    steps = []
    last = -lead
    room = width-4
    best = ([],0)
    while True:
        heads = [row[j][0] for row,j in zip(tracks,pos)]
        deadline = min(t-fan//2-3*(i//2)-1 for i,t in enumerate(heads))
        wait = min(4*(room-1),deadline-last)
        if wait>0 and last+wait+lead>=8:
            best = (steps.copy(),last+wait+lead)
        tick = min(heads)
        which = [i for i,t in enumerate(heads) if t==tick]
        chord = [tone for i in which for tone in tracks[i][pos[i]][1]]
        length = (tick-last+3)//4
        if (len(chord)>3 or room<length+3 or
                any(pos[i]+1==len(tracks[i]) for i in which)):
            break
        steps.append((tick,chord))
        room -= length+1
        last = tick
        for i in which:
            pos[i] += 1
    return best


def _common_stem(tracks):
    """Carry both tracks on one rail until their first four-note chord."""
    from collections import defaultdict
    columns = defaultdict(list)
    for row in tracks:
        for tick,tones in row:
            columns[tick].extend(tones)
    fork = min((t for t,c in columns.items() if len(c)>3),default=None)
    if fork is None:
        raise ValueError('no second rail needed')
    early = [(t,columns[t]) for t in sorted(columns) if t<fork]
    left,right = [[p for p in row if p[0]>=fork] for row in tracks]
    return [early+left,right]


def _deck_plan(tracks,lead,width,fan):
    """Find a U with diodes on both sides of the dust turn and the lift.

    A common line serves every track until a fourth note needs a parallel
    conductor. Leave each outgoing rail a diode after its transverse tap.
    """
    if len(tracks)<2 or width<12 or not all(tracks):
        return None
    cursor = [0]*len(tracks)
    line = []
    last = 2-lead
    # The input uses two diodes to reach z=-3. One more leaves the lift.
    while len(line)<2*width-5:
        heads = [row[j][0] for row,j in zip(tracks,cursor)]
        deadline = min(t-fan//2-3*(i//2)-2 for i,t in enumerate(heads))
        t = min(heads)
        ids = [i for i,u in enumerate(heads) if u==t]
        chord = [tone for i in ids for tone in tracks[i][cursor[i]][1]]
        stop = len(chord)>3 or any(cursor[i]+1==len(tracks[i]) for i in ids)
        until = deadline if stop else t
        if until<=last:
            break
        while last<until and len(line)<2*width-5:
            delay = min(4,until-last)
            last += delay
            line.append((last,delay))
        if stop or last<t:
            break
        line.append((t,chord))
        for i in ids:
            cursor[i] += 1
    # Shortening the line can put the first unconsumed attack too close
    # to the fork. Check all three-dimensional tap distances again.
    for length in range(len(line),width-1,-1):
        tick,diode = line[length-1]
        if not isinstance(diode,int):
            continue
        played = next((t for t,c in reversed(line[:length]) if isinstance(c,list)),None)
        if any(tick+1+fan//2+3*(i//2)>=next(t for t,_ in row if played is None or t>played)
               for i,row in enumerate(tracks)):
            continue
        for seam in range((length+4)//2,width):
            if 2*seam+2-length>=width-3:
                break
            if all(isinstance(line[k][1],int) for k in (seam-1,seam)):
                return line[:length],seam


def _emit_deck(w,plan,groups,sizes):
    line,seam = plan
    _put(w,(0,0,-1),_rep('south'))
    _put(w,(0,0,-2),_rep('south'))
    _put(w,(0,0,-3),STONE)
    # A dust-only turn between consecutive diodes consumes no redstone tick.
    _turn(w,seam+1,0,-3,1,0,(),dust_only=True)
    for k,(tick,item) in enumerate(line):
        x,z = (k+1,-3) if k<seam else (2*seam-k,0)
        if isinstance(item,int):
            _put(w,(x,0,z),_rep('west' if k<seam else 'east',item))
        else:
            for dz,tone in zip((0,1,-1),item):
                groups[tick].append([(x,0,z+dz),tone,-1,0])
            sizes[len(item)] += 1
    _tight_riser(w,x,0,0)
    _put(w,(x,3,0),_rep('west'))
    _put(w,(x+1,3,0),STONE)
    return x+1,line[-1][0]+1


def build_main(events, width, lead=None, *, sites=None, layer_pitch=4, tracks=None,
               fold_wait=0, narrow=False, tight_fan=False, _tall=(), spare_slots=False,
               shared_pickup=False, overhang=0, late_fork=False, shared_deck=False):
    """Emit Compact with the same launch point, lead and site map as Conveyor."""
    if type(width) is not int or width < 8:
        raise ValueError('width must be at least 8')
    if layer_pitch not in (3,4):
        raise ValueError('layer pitch must be 3 or 4')
    if tracks is None:
        tracks = _tracks(events, 2*width)
    original = tracks
    if late_fork:
        if len(tracks)!=2 or fold_wait:
            raise ValueError('late fork requires a plain two-rail bank')
        tracks = _common_stem(tracks)
    fork = None
    from collections import defaultdict
    groups = defaultdict(list)
    spares = {}
    if fold_wait:
        from .reference_main import _loop, _plan
    narrow = narrow and not fold_wait and len(tracks)==1 and all(len(c)<=2 for _,c in tracks[0])
    reserved = set()
    folds = saved = 0
    swapped = moved = 0
    fan = 2 if tight_fan else 4
    required = max((3*(i//2)+fan//2+1-row[0][0] for i,row in enumerate(tracks)), default=0)
    if lead is None:
        lead = max(2, required)
    if type(lead) is not int or lead < max(0, required):
        raise ValueError('missing isolation delay')
    w = {(0,0,0):STONE}
    points = []
    sizes = [0]*4
    turns = sinks = rises = 0
    # The flat pickup reaches only the innermost two lanes. A raised
    # fork clears the return and feeds every transverse tap.
    pickup,shared = _pickup(tracks[:2],lead,width,fan) if shared_pickup and tight_fan and not late_fork else ([],0)
    base = 0
    last = -lead
    deck = _deck_plan(tracks,lead,width,fan) if shared_deck and not (late_fork or fold_wait) else None
    floor = 0
    if deck:
        base,last = _emit_deck(w,deck,groups,sizes)
        shared = last+lead
        pickup = [(t,c) for t,c in deck[0] if isinstance(c,list)]
        turns = rises = 1
        floor = 3
    elif shared:
        for tick,chord in [*pickup,(shared-lead,[])]:
            delay = tick-last
            while delay:
                base += 1
                _put(w,(base,0,0),_rep('west',min(4,delay)))
                delay -= min(4,delay)
            base += 1
            if chord:
                for dz,tone in zip((0,1,-1),chord):
                    groups[tick].append([(base,0,dz),tone,0,0])
                sizes[len(chord)] += 1
            else:
                _put(w,(base,0,0),STONE)
            last = tick
    _put(w,(base,floor,-1),_rep('south'))
    _put(w,(base,floor,-2),STONE)
    for i, row in enumerate(tracks):
        if shared and not deck and i==2:
            base = 0
            for s in (-1,1) if len(tracks)>3 else (-1,):
                _put(w,(0,0,s),_rep('south' if s<0 else 'north'))
                _put(w,(0,0,2*s),STONE)
        side = 1 if i%2 else -1
        z = side*(fan+6*(i//2))
        direction = 'north' if side > 0 else 'south'
        if not (late_fork and i):
            for q in range(abs(z)-(fan if i<2 else 6)+2, abs(z)+1, 2):
                if (base,floor,q*side) not in w:
                    _put(w, (base,floor,(q-1)*side), _rep(direction))
                    _put(w, (base,floor,q*side), STONE)
        offset = shared if deck or i<2 else 0
        last = abs(z)//2 - lead + offset
        x, y, sign = base+1, floor, 1
        level = 0
        if late_fork and i:
            if not fork:
                raise ValueError('no clear inner note to drive the opposite rail')
            u,y,sign,side,level,source = fork
            for q in range(-fan+1,fan+1):
                _put(w,(u,y,q),_rep('north') if (q+fan)%2 else STONE)
            last = source+fan
            x = u+sign
        for tick, tones in row:
            if offset and tick<=offset-lead:
                continue
            wait = tick-last
            if wait<=0:
                raise ValueError('nonpositive joint delay')
            while wait:
                # Once above the fan, the return can run back over the ramp.
                reach = overhang if level else 0
                if late_fork and y<10:
                    # Leave the listener's launch staircase clear.
                    reach = min(2,reach)
                if deck and not level and i+2<len(tracks):
                    # The transverse feed to the next lane crosses this U.
                    reach = -base-1
                room = width-x+1 if sign > 0 else x-3+reach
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
            if (late_fork and not i and z==-fan and len(tones)<=2 and
                    tick+fan<tracks[1][0][0] and 5<=x<=width-3):
                # The strongly powered centre note can feed both the next
                # diode and a transverse chain. Reserve the inward side.
                slots = (0,-1)
                fork = (x,y,sign,-side,level,tick)
            if spare_slots and not narrow and not fold_wait:
                spares[x,y,z] = (z+side,z-side)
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
                # A free side slot on any simultaneous rail can receive the
                # sand note. Keep the through conductor at its old centre.
                x,y,z = slot[0]
                for centre in group:
                    a,h,c = centre[0]
                    if (a,h,c) not in spares:
                        continue
                    for v in spares[a,h,c]:
                        dest = (a,h,v)
                        if (dest in occupied or dest in w or (a,h-1,v) in w or
                                (a,h+1,v) in w or not clear([dest])):
                            continue
                        if (x,y,z) in spares:
                            _put(w,(x,y,z),STONE)
                        occupied.remove((x,y,z))
                        occupied.add(dest)
                        slot[0] = dest
                        moved += 1
                        break
                    else:
                        continue
                    break
                else:
                    extra.add(tuple(slot[2:]))
                continue
            other = min(targets,key=lambda p:p[2]!=slot[2])
            swapped += other[2]==slot[2]
            moved += other[2]!=slot[2]
            slot[1],other[1]=other[1],slot[1]
    if extra:
        if layer_pitch!=3 or not extra.difference(_tall):
            raise ValueError('sand support collision')
        return build_main(events,width,lead,sites=sites,layer_pitch=3,tracks=original,
                          fold_wait=fold_wait,narrow=narrow,tight_fan=tight_fan,_tall=set(_tall)|extra,
                          spare_slots=spare_slots,shared_pickup=shared_pickup,overhang=overhang,
                          late_fork=late_fork,shared_deck=shared_deck)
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
    if deck:
        stats.update(deck_tap=[base,floor,0],shared_rows=len(tracks))
    if fork:
        stats.update(fork_tick=source,shared_rt=source+lead,
                     pickup_boxes=sum(len(c) for t,c in tracks[0] if t<=source))
    elif shared:
        stats.update(shared_rt=shared,pickup_boxes=sum(len(c) for t,c in pickup))
    return w,lead,stats
