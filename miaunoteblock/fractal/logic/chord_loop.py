"""Finite chord oscillators. Input is one 2 gt pulse into the origin."""
from .physical import STONE, LEVER, _put, _note, _rep, _support
from .loop import _dust


def ribbon(world, start, step, tones):
    """Climb onto a row of conductors and weakly power both flanks."""
    x,y,z = start
    dx,dz = step
    if abs(dx)+abs(dz)!=1 or not 1<=len(tones)<=26:
        raise ValueError('need a cardinal line within dust range')
    wire = _dust(east='side',west='side') if dx else _dust(north='side',south='side')
    notes = []
    for i,tone in enumerate(tones):
        if i%2==0:
            _put(world,(x,y,z),STONE)
            _put(world,(x,y+1,z),wire)
        side = 1 if i%2 else -1
        pos = x+side*dz,y,z+side*dx
        _note(world,pos,tone)
        notes.append(pos)
        if i%2:
            x,z = x+dx,z+dz
    return notes


def chord_loop(tones, length, *, tight_lock=False):
    """Return local blocks, two phases in firing order, and first onset in rt."""
    if not tones or length<5:
        raise ValueError('empty or too short for a shared loop')
    w = {(0,0,0):STONE, (-1,0,1):_dust(east='side',west='side'),
         (0,0,2):_rep('north'), (1,0,2):_rep('south')}
    parallel = len(tones)>2
    if parallel:
        if length%2==0:
            raise ValueError('ribbon requires the lock on the left')
        w[0,0,1] = _dust(west='side',east='side',south='side')
        w[1,0,1] = _dust(south='side',west='side',east='up')
        w[0,0,3] = _dust(north='side',east='side',south='up')
        w[1,0,3] = _dust(west='side',north='side')
        first = ribbon(w,(2,0,1),(1,0),tones)
        second = ribbon(w,(0,0,4),(0,1),tones)
        lead = 0
    else:
        w[0,0,1] = _dust(west='side',south='side')
        w[1,0,3] = _dust(north='side',south='side')
        first = [(0,0,3),(-1,0,3)][:len(tones)]
        second = [(1,0,1),(2,0,1)][:len(tones)]
        for phase in (first,second):
            for p,tone in zip(phase,tones):
                _note(w,p,tone)
        lead = 1
    # Stop the diode that would produce the next strike. Its side input
    # must remain high while the last pulse drains out of the other phase.
    left = (length+lead)%2==1
    lock = length+lead
    sign = -1 if left else 1
    # A left return has 2*span-1 diodes, a right return 2*span-2.
    span = max(2 if tight_lock and left and not parallel else 3,
               (lock+(4 if left else 8)+7)//8)
    end = span*sign
    w[end,0,0] = w[end,0,2] = STONE
    path = [(x,0,'east' if left else 'west') for x in range(sign,end,sign)]
    path.append((end,1,'north'))
    path.extend((x,2,'west' if left else 'east') for x in range(end-sign,0 if left else 1,-sign))
    spare = lock-len(path)
    for x,z,side in path:
        d = min(3,spare)
        _put(w,(x,0,z),_rep(side,d+1))
        spare -= d
    return _support(w), (first,second), lead


def add_cover(world, note, *, reach=2):
    """Vertical shutter with a lever. Reach one uses the bare piston head."""
    from .shutter import shutter
    x,y,z = note
    switch = (x,y+2+reach,z)
    if switch in world:
        raise ValueError('blocked shutter switch')
    shutter(world,note,(0,1,0),reach)
    _put(world,switch,LEVER)
    return switch
