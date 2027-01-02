"""Fill the space above the delayed overflow lanes with a shared mid-song bank."""
from collections import Counter
from .frequent import Bank, roll
from .tree_select import X, _fold, _ramp
from .physical import STONE, _put, _rep
from .reference_main import _wire


def middle(score, mined):
    """Lower the complete content index onto one two-call physical port.

    The opening and approach already own their space. Only after matching
    do we check which pairs fit between them and can share a replay line.
    A fold has two endpoints, two legs and a turn, so gap+1 must be >=5.
    """
    from .content_lr import ContentIndex
    from collections import defaultdict
    residual, opening, approach = mined[2], mined[5], mined[7]
    index = ContentIndex(residual)
    start = opening.start + 2*opening.gap
    stop = approach.start
    if not any(start<=t<stop for t in index.ticks):
        raise ValueError('empty middle')

    ports = defaultdict(Counter)
    pairs = 0
    for left,right,common in index.common_attacks():
        pairs += 1
        t,u = index.ticks[left],index.ticks[right]
        gap = u-t
        if t<start or u>=stop or gap+1<5:
            continue
        # A copy at t may already be the second call of an earlier pair.
        # The attacks arrive in order, so u is still entirely unspent.
        body = ports[gap]
        for (i,k),n in common:
            free = residual[t,i,k]-body[t-gap,i,k]
            if free>0:
                body[t,i,k] = min(n,free)
    gains = {gap:body.total() for gap,body in ports.items()
             if body and max(c.total() for c in roll(body).values())<=6}
    if not gains:
        raise ValueError('no two-track phrase')
    # Break equal savings by the cost of the physical fold.
    gap = max(gains,key=lambda g:(gains[g],-g))
    notes = ports[gap]
    positions = {t:j for j,t in enumerate(sorted(roll(score)))}
    runs = []
    previous = None
    for t in sorted(roll(notes)):
        pair = positions[t],positions[t+gap]
        if previous and pair==(previous[0]+1,previous[1]+1):
            runs[-1][1] = t
            runs[-1][2] += 1
        else:
            runs.append([t,t,1])
        previous = pair
    best = Bank(0,gap,notes,runs)
    if not best.expanded()<=residual:
        raise ValueError('overlapping allocation')
    return best,dict(window=[start,stop],runs=runs,gap=gap,gains=gains,
                     matched_pairs=pairs,method='ordered_chord_intersections')


def feed(w,gap,*,through=False):
    """Tap at z=4 (rt 2), split at y=9 and climb together to y=31.
    The later pulse must not reach the root or the intro bank.
    """
    z=4
    _put(w,(X+1,0,z),_rep('west'))
    for y in range(10):
        x=X+2+y%2
        _put(w,(x,y-1,z),'minecraft:glass')
        up=('west' if y%2 else 'east') if y<9 else None
        _put(w,(x,y,z),_wire('east','west',up=up))
    _put(w,(X+4,9,z),_rep('west'))
    for q in range(4,9):
        _put(w,(X+5,9,q),STONE if q%2==0 else _rep('north'))
    if not through:
        folded={}
        _fold(folded,4,6,gap+1,1,1)
        for (x,y,q),s in folded.items(): _put(w,(x+5,y+9,q),s)
    # Return on the outside of the overflow bank. Its input bus occupies
    # x=-2 at y=18 and the main bus crosses the same column at y=24.
    for x in range(X+1,X+5): _put(w,(x,9,8),_rep('east'))
    _put(w,(X,9,8),STONE)
    _put(w,(X,9,9),_rep('north'))
    _put(w,(X,9,10),STONE)
    climb={}
    _ramp(climb,10,22,dx=-2)
    for (x,y,q),s in climb.items(): _put(w,(x,y+9,q),s)
    _put(w,(-2,31,10),STONE)
    if through:
        return
    _put(w,(-2,31,9),_rep('south'))
    _put(w,(-2,31,8),STONE)
    _put(w,(-1,31,8),_rep('west'))
    return (0,31,8),16


def clock_feed(w,gap,first,lead,lamps,*,quarter=None):
    """Send a single pulse through the divider, then make both replay edges."""
    from .long_score import _rotate_ramp
    from .tree_select import _divider
    # The old feed spends 14 rt reaching the upper stone. After the
    # divider: 1 lateral, 3 ramp, 1 lateral, 1 bypass and 9 on the return.
    # Leave four full repeaters of slack and 3 rt for the bank isolation.
    shift = first-16
    wait = lead+shift-14-15-3
    if wait<400:
        raise ValueError('short replay pickup')
    if quarter:
        from .quarter_clock import quarter_feed
        # The first common input diode rises 9 rt before the old input.
        clock=quarter_feed(w,*quarter,wait+9)
        entry=[X+1,0,10]
    else:
        feed(w,gap,through=True)
        timer,edges = {},[]
        clock = _divider(timer,wait,14,edges)
        for (x,y,z),state in timer.items():
            _put(w,(x-X-2,31+y,z),state)
        lamps.extend([[x-X-2,31+y,z,events] for x,y,z,events in edges])
        entry=[-1,31,10]
    _put(w,(-2,31,18),STONE)
    _put(w,(-3,31,18),_rep('east'))
    _put(w,(-4,31,18),STONE)
    rise = {}
    _ramp(rise,0,4,8)
    for (x,y,z),state in rise.items():
        _put(w,(-4,31+y,18-x),_rotate_ramp(state,-1))
    _put(w,(-4,35,10),STONE)
    _put(w,(-3,35,10),_rep('west'))
    fold = {}
    _fold(fold,10,12,gap+1,1,1)
    for (x,y,z),state in fold.items():
        _put(w,(x-X-2,35+y,z),state)
    for z in (10,12):
        _put(w,(-2,35,z),STONE)
    _put(w,(-2,35,11),_rep('north'))
    for z in (13,14):
        _put(w,(-2,35,z),STONE if z==14 else _rep('north'))
    for x in range(-6,-2):
        _put(w,(x,35,14),STONE if x%2==0 else _rep('east'))
    for z in range(8,14):
        _put(w,(-6,35,z),STONE if z%2==0 else _rep('south'))
    for x in range(-5,0):
        _put(w,(x,35,8),STONE if x%2==0 else _rep('west'))
    return shift,dict(clock=clock,clock_input=entry,clock_output=[2,31,18],
                      clock_probe=[3,31,18],replay_gap=gap)
