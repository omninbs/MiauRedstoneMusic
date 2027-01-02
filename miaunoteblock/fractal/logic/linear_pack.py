"""Repack linear banks at their entrances and fold tall terminal rows sideways."""
from math import dist

from ..render import world_bounds
from .edge_fold import GLASS,_wire
from .fork_sustain import _delay
from .joint_layout import FRAMES
from .loop import _dust
from .physical import STONE,_rep


def _linear(state):
    return not any(s in state for s in ('lever','observer','piston','comparator','bulb','torch'))


def _move(w,meta,remove,add,positions,axis):
    """Test the entire proposed envelope and all sounding columns before committing."""
    if (not positions or len(remove)<len(add) or (w.keys() & add.keys())-remove
            or not remove<=w.keys() or any(not _linear(w[p]) for p in remove)):
        return
    trial = w.copy()
    for q in remove:
        del trial[q]
    trial.update(add)
    b = world_bounds(trial)
    old = world_bounds(w)
    if b['size'][axis]>=old['size'][axis] or any(i>j for i,j in zip(b['size'],old['size'])):
        return
    for x,y,z in add:
        if 'note_block' in trial.get((x,y-1,z),''):
            return
        state = trial[x,y,z]
        if (any(s in state for s in ('wire[','repeater[')) or state=='minecraft:sand') and (x,y-1,z) not in trial:
            return
    for (x,y,z),(u,v,k) in positions.items():
        if ((u,v+1,k) in trial or dist(meta['ear'],(u,v,k))>=46 or
                w[x,y,z]!=trial[u,v,k] or w.get((x,y-1,z))!=trial.get((u,v-1,k))):
            return
    for s in meta['sites']:
        q = tuple(s[:3])
        if q in positions:
            s[:3] = positions[q]
    w.clear()
    w.update(trial)
    return dict(boxes=len(positions),saved=len(remove)-len(add),size=b['size'])


def _neck(w,meta,x,y,z,d,n):
    # An unbranched input can pay the turn delay on its incoming diode.
    # At a live fork, adjust only the outgoing line before its first note.
    inside,outside = (x,y,z+d),(x,y,z-d)
    if not (w.get(inside)==w.get(outside)==w.get((x,y-1,z))==STONE and
            _delay(w,(x,y,z),'south' if d==1 else 'north')==1 and
            _delay(w,(x+1,y,z-d),'west')):
        return
    entry = x-1,y,z+d
    delay = _delay(w,entry,'west')
    if not delay:
        return
    band = {q for q in w if (q[2]-z)*d<=0 and q[1]>=y-2}
    if any((a,h,z+d) in w and (a,h,z)!=(x,y,z)
           for a,h,k in band if k==z):
        return
    if any(h==y-2 and (a,h-1,k) in w for a,h,k in band):
        return
    remove = band.copy()
    band.difference_update(((x,y,z),(x,y-1,z)))
    add = {}
    if n==2:
        if delay>=4 or any((u,y,v) in w for u,v in ((x+1,z+d),(x,z+2*d))):
            return
        band.remove(outside)
        remove.add(entry)
        add[entry] = _rep('west',delay+1)
    else:
        add[x,y-1,z] = STONE
        # The wire replacing the outer corner sits on the old support.
        room = x+1
        while (t:=_delay(w,(room,y,z-d),'west'))==4:
            room += 1
        if not t:
            return
    positions = {}
    for p in band:
        a,h,k = p
        dest = a,h,k+d*n
        if dest in add:
            return
        add[dest] = w[p]
        if 'note_block' in w[p]:
            positions[p] = dest
    if n==1:
        add[x,y,z] = _dust(east='side',west='side')
        add[room,y,z] = _rep('west',t+1)
    result = _move(w,meta,remove,add,positions,2)
    if result:
        return dict(kind='neck',at=(x,y,z),shift=d*n,**result)


def _flatten(w,meta,x,y,z,side):
    # Replace one 3-high glass return by a flat, 3-wide hairpin.
    # Mirror the terminal row so its second leg faces away from the input.
    stair = {(x-1,y,z),(x-1,y+1,z),(x-2,y+1,z),(x-2,y+2,z),(x-1,y+2,z),(x-1,y+3,z)}
    if not _delay(w,(x+1,y+3,z),'west'):
        return
    for a,h in ((x,y),(x-1,y+1),(x-2,y+2),(x-1,y+3),(x,y+3)):
        if not _wire(w,(a,h,z)) or w.get((a,h-1,z))!=GLASS:
            return
    band = {q for q in w if q[1] in (y+2,y+3) and -1<=(z-q[2])*side<=4}-stair
    occupied = band|stair
    if any((a,h,k+j) in w and (a,h,k+j) not in occupied
           for a,h,k in band for j in (-1,1)):
        return
    for a,h,k in list(band):
        if 'instrument=snare' in w[a,h,k]:
            if w.get((a,h-2,k))!=STONE:
                return
            band.add((a,h-2,k))
    remove = band|stair|{(x,y,z)}
    add = {}
    positions = {}
    for p in band:
        a,h,k = p
        dest = a,h-3,2*z-k+3*side
        add[dest] = w[p].replace('south','TEMP').replace('north','south').replace('TEMP','north')
        if 'note_block' in w[p]:
            positions[p] = dest
    for i in (1,2):
        add[x,y,z+i*side] = _dust(north='side',south='side')
        add[x,y-1,z+i*side] = STONE
    add[x,y,z] = _dust(east='side',**{('south' if side==1 else 'north'):'side'})
    add[x,y,z+3*side] = _dust(east='side',**{('north' if side==1 else 'south'):'side'})
    result = _move(w,meta,remove,add,positions,1)
    if result:
        return dict(kind='flat',at=(x,y,z),side=side,**result)


def _compact_east(w,meta):
    edits = []
    for d in (1,-1):
        edge = world_bounds(w)['min' if d==1 else 'max'][2]
        for x,y,z in sorted(w):
            if not 1<=(z-edge)*d<=6 or not _delay(w,(x,y,z),'south' if d==1 else 'north'):
                continue
            edit = _neck(w,meta,x,y,z,d,2) or _neck(w,meta,x,y,z,d,1)
            if edit:
                edits.append(edit)
                break
    while True:
        y = world_bounds(w)['max'][1]-3
        for x,h,z in sorted(w):
            if h!=y or not _wire(w,(x,y,z)):
                continue
            edit = _flatten(w,meta,x,y,z,1) or _flatten(w,meta,x,y,z,-1)
            if edit:
                edits.append(edit)
                break
        else:
            return edits


def compact_linear(w,meta):
    """Try each forward direction. Both lateral sides are searched in local space."""
    edits = []
    for frame in FRAMES:
        if frame.u[0]*frame.v[1]-frame.u[1]*frame.v[0] != 1:
            continue
        local = {frame.to_local(p):frame.state(s) for p,s in w.items()}
        rows = [[*frame.to_local(p),ts] for *p,ts in meta['sites']]
        info = dict(ear=frame.to_local(meta['ear']), sites=rows)
        changes = _compact_east(local,info)
        if not changes:
            continue
        w.clear()
        w.update((frame.to_world(p),frame.state(s,True)) for p,s in local.items())
        for original,row in zip(meta['sites'],rows):
            original[:3] = frame.to_world(row[:3])
        for edit in changes:
            edit['at'] = frame.to_world(edit['at'])
            if frame.u != (1,0):
                edit['forward_xz'] = frame.u
            if frame.u[1]:
                edit['size'] = edit['size'][::-1]
            edits.append(edit)
    return edits
