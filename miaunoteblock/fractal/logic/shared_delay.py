"""Branch late from a parallel wait after Gray selection, preserving both clocks."""
from math import dist
from .fork_sustain import _delay
from .loop import _dust
from .physical import STONE, _rep, _put, _support


def _straight(w,x,y,z,step):
    while (d:=_delay(w,(x,y,z),'east')):
        yield (x,y,z),d
        x += step


def _budget(w,line,total):
    if not len(line)<=total<=4*len(line):
        raise ValueError('delay outside available turn')
    # Spread shorter waits across diodes. Preserve longer pulses at entry.
    floor = min(2,total//len(line))
    spare = total-floor*len(line)
    for p,face in line:
        extra = min(spare,4-floor)
        _put(w,p,_rep(face,floor+extra))
        spare -= extra


def _branch(x,y,z,lower_end,remaining,upper):
    # x,y,z is the new turn on the lower rail. One raised wire takes
    # power from the second corner without introducing a reverse path.
    w = {}
    for u,v in ((x,z),(x,z+3),(x-4,z+3),(x-4,z)):
        _put(w,(u,y,v),STONE)
    for dz in (1,2):
        _put(w,(x,y,z+dz),_rep('north',4))
    back = [((x-i,y,z+3),'east') for i in (1,2,3)]
    back += [((x-4,y,z+i),'south') for i in (2,1)]
    back += [((u,y,z),'east') for u in range(x-5,lower_end,-1)]
    _budget(w,back,remaining)
    _put(w,(x,y+1,z+3),_dust(west='side',east='side'))
    for dx,dz in ((3,3),(3,1),(5,1),(5,4)):
        _put(w,(x+dx,y+1,z+dz),STONE)
    high = [(1,3,'west'),(2,3,'west'),(3,2,'south'),(4,1,'west'),
            (5,2,'north'),(5,3,'north'),(4,4,'east'),(3,4,'east')]
    _budget(w,[((x+dx,y+1,z+dz),face) for dx,dz,face in high],upper)
    return _support(w)


def bridges(world,sites,voice,ear):
    """Find complete westbound waits. Their end notes must have identical calls."""
    calls = voice['calls']
    onsets = {(a,b,c):ts[0] for a,b,c,ts in sites if [u-ts[0] for u in ts]==calls}
    for note,t in onsets.items():
        a,b,c = note
        if world.get((a,b,c+1))!=STONE or not _delay(world,(a-1,b,c+1),'east'):
            continue
        old = list(_straight(world,a+1,b,c+1,1))
        if not old:
            continue
        source = (a+len(old)+1,b,c+1)
        if onsets.get(source)!=t-sum(d for p,d in old):
            continue
        x,y,z = a-2,b-1,c-3
        low = list(_straight(world,x,y,z,-1))
        end = (x-len(low),y,z)
        if len(low)<6 or end not in onsets or not _delay(world,(x+1,y,z),'east'):
            continue
        arrival = onsets[end]-sum(d for p,d in low)+8
        if arrival<0:
            continue
        try:
            add = _branch(x,y,z,end[0],onsets[end]-arrival,t-arrival)
        except ValueError:
            continue
        delete = {p for p,d in old+low}
        # Matching endpoints alone cannot rule out a side lock or a tap
        # along the original wait. Only replace isolated repeater runs.
        if any((i,j,k+h) in world for i,j,k in delete for h in (-1,1)):
            continue
        if any(world.get((i,j+1,k)) not in (None,STONE) for i,j,k in delete):
            continue
        supports = {(i,j-1,k) for i,j,k in delete}
        if any(world.get(p)!=STONE for p in supports):
            continue
        delete.update(supports)
        moved = a,b,c+2
        if dist(ear,moved)>=46 or (a,b+1,c+2) in world:
            continue
        # Carry the instrument and the gravity support with the note.
        depth = 3 if 'instrument=snare' in world[note] else 2
        if any((a,b-i,c) not in world or (a,b-i,c+2) in add for i in range(depth)):
            continue
        for i in range(depth):
            delete.add((a,b-i,c))
            add[a,b-i,c+2] = world[a,b-i,c]
        saved = len(delete)-len(add)
        diodes = len(old)+len(low)-sum('repeater[' in s for s in add.values())
        if (saved<=0 or diodes<=0 or (world.keys() & add.keys())-delete
                or any('note_block' in world.get((i,j-1,k),'') or
                       'note_block' in add.get((i,j-1,k),'') for i,j,k in add)):
            continue
        yield dict(add=add,delete=delete,note=note,moved=moved,tap=(x,y,z+3),
                   arrival=arrival,lower_end=onsets[end],upper_end=t,old_wait=t-onsets[source],
                   blocks=saved,repeaters=diodes)


def share_wait(world,meta):
    """Compare complete bypasses on the first Gray tree, including all supports."""
    bank = meta['routes'][0]['bank']
    if not bank.get('gray_readers'):
        return
    options = []
    first = 0
    for i,v in enumerate(bank['voices']):
        last = first+v['boxes']
        for choice in bridges(world,meta['sites'][first:last],v,meta['ear']):
            options.append((i,choice))
        first = last
    if not options:
        return
    i,choice = max(options,key=lambda pair:(pair[1]['blocks'],pair[1]['repeaters']))
    for p in choice.pop('delete'):
        del world[p]
    world.update(choice.pop('add'))
    row, = [s for s in meta['sites'] if tuple(s[:3])==choice['note']]
    row[:3] = choice['moved']
    bank['voices'][i]['blocks'] -= choice['blocks']
    return dict(voice=i,choices=len(options),**choice)


def riser_waits(world,sites,voice):
    """Share a late pulse between two parallel glass risers on one voice."""
    calls = voice['calls']
    ends = {}
    for x,y,z,ts in sites:
        if [u-ts[0] for u in ts]!=calls:
            continue
        line = list(_straight(world,x-1,y,z,-1))
        if not line:
            continue
        a = x-1-len(line)
        # A rotated schematic can list the state properties in any order.
        wire = world.get((a,y,z),'')
        if ('redstone_wire[' not in wire or not all(part in wire for part in
                ('west=up','east=side','north=none','south=none','power=0')) or
                world.get((a,y-1,z))!='minecraft:glass' or
                'redstone_wire[' not in world.get((a-1,y+1,z),'') or
                world.get((a-1,y,z))!='minecraft:glass'):
            continue
        ends[a,y,z] = ts[0]+sum(t for p,t in line),line
    for tap,(start,source) in ends.items():
        a,y,z = tap
        for (b,h,k),(finish,target) in ends.items():
            width = k-z
            if (b,h)!=(a,y) or width<4 or finish<=start:
                continue
            gap = finish-start
            if gap>4*(width-2+2*(len(target)-2)):
                continue
            # U-shaped delay. Each corner is a strongly powered conductor.
            # The far end retains its original westward repeater input.
            run = max(2,1+((gap+3)//4-(width-2)+1)//2)
            if run>=len(target):
                continue
            delete = {q for (x,j,u),_ in target for q in ((x,j,u),(x,j-1,u))}
            if (any(world.get((x,j-1,u))!=STONE or
                    any((x,j,u+v) in world for v in (-1,1)) or
                    world.get((x,j+1,u)) not in (None,STONE)
                    for (x,j,u),_ in target) or
                    any((a,y,z+v) in world for v in (-1,1))):
                continue
            add = {(a,y,z+2):STONE,(a+run,y,z+2):STONE,(a+run,y,k):STONE}
            line = [((a,y,z+1),'north')]
            line += [((a+i,y,z+2),'west') for i in range(1,run)]
            line += [((a+run,y,j),'north') for j in range(z+3,k)]
            line += [((a+i,y,k),'east') for i in range(run-1,0,-1)]
            if not len(line)<=gap<=len(line)*4:
                continue
            _budget(add,line,gap)
            _support(add)
            add[tap] = _dust(west='up',east='side',south='side')
            if ((world.keys() & add.keys())-delete-{tap} or
                    any('note_block' in world.get((x,j-1,u),'') for x,j,u in add)):
                continue
            saved = len(delete)-len(add)+1
            if saved>0 and len(target)>len(line):
                yield dict(add=add,delete=delete,tap=tap,endpoint=(b,h,k),arrival=start,
                           inputs={(a+len(source)+1,y,z),(b+len(target)+1,h,k),
                                   *(p for p,_ in source)},
                           upper_end=finish,old_wait=sum(t for p,t in target),
                           blocks=saved,repeaters=len(target)-len(line))
