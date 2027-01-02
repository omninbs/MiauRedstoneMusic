"""Read a single intermediate address from a dark, five-bit LR divider."""
from .loop import _dust
from .physical import STONE, _comp, _put, _rep
from .tree_select import X, _line_budget, _ramp


def quarter_feed(w, clock, turn, delay):
    """Pulse once when the two most significant bits first change from 11 to 10.

    The caller owns the common launch and the output stone at (-2,31,18).
    Delay is measured from the first approach diode to the output diode.
    """
    if clock['cycles']!=32:
        raise ValueError('quarter tap needs a five-bit divider')
    a=turn+11  # second MSB, before the final reflection in X
    fall=turn-X+6+8*clock['period']
    # Two read stages, four pulse-shaper stages, then 16 rt to the exit.
    trim=delay-fall-22
    run=[(x,9,'east') for x in range(a-8,-5,-1)]
    # Both endpoints need a diode. At most every other interior cell
    # can be a conductor, including for trims shorter than the row.
    max_solid=(len(run)-1)//2
    if not len(run)-max_solid<=trim<=4*len(run):
        raise ValueError('quarter tap outside trim range')

    # Detour the return through Z=12 without changing the loop period.
    # Four conducting corners leave eight slots for the original delay.
    replaced=[(x,0,10) for x in range(a-3,a+5)]
    states=[w.get(p,'') for p in replaced]
    if not all('repeater[' in s or 'redstone_wire[' in s for s in states):
        raise ValueError('unexpected clock return')
    budget=sum(int(s.split('delay=')[1][0]) for s in states if 'repeater[' in s)
    path=[(a+4,11,'north')]+[(x,12,'east') for x in range(a+3,a-3,-1)]+[(a-3,11,'south')]
    local={}
    _line_budget(local,path,budget)
    def put(x,y,z,s):
        _put(local,(x,y,z),s)
    for x in (a-3,a+4):
        for z in (10,12):
            put(x,0,z,STONE)

    # MSB AND NOT second MSB. The slower MSB cannot open the gate
    # before its side input settles on the initial carry.
    subtract=_comp('east').replace('compare,','subtract,')
    for x in (a,a+2):
        put(x,0,9,_comp('north'))
    put(a+2,0,10,STONE)
    put(a+1,0,10,_rep('east'))
    put(a,0,10,subtract)
    put(a-1,0,10,_dust(east='side',north='up'))
    put(a-1,0,9,'minecraft:glass')
    put(a-1,1,9,_dust(south='side',west='up'))
    put(a-2,1,9,'minecraft:glass')
    put(a-2,2,9,_dust(east='side',west='side'))

    # The decoded level lasts a quarter of the run. Its delayed copy
    # closes the subtract gate after four rt, before the replay fold.
    put(a-3,2,9,_rep('east'))
    put(a-4,2,9,STONE)
    for x in (a-5,a-6):
        put(x,2,9,_rep('east'))
        put(x,2,11,_rep('east'))
    put(a-4,2,10,_rep('north',3))
    put(a-4,2,11,STONE)
    put(a-7,2,11,STONE)
    put(a-7,2,10,_rep('south'))
    put(a-7,2,9,subtract)
    # Isolated conductors can replace alternating diodes, without
    # requiring a support underneath. Preserve the two end diodes.
    row={}
    spare=min(max_solid,len(run)-(trim+3)//4)
    solid={2*i+1 for i in range(spare)}
    _line_budget(row,[p for i,p in enumerate(run) if i not in solid],trim)
    for i in solid:
        put(run[i][0],2,9,STONE)
    for (x,_,z),s in row.items():
        put(x,2,z,s)
    # Join the existing upper approach in the outside aisle.
    for y in range(2,10):
        z=9-y%2
        put(-5,y-1,z,'minecraft:glass')
        put(-5,y,z,_dust(north='up' if z==9 else 'side',
                          south='up' if z==8 and y<9 else 'side',
                          east='side' if y==2 else 'none',west='side' if y==9 else 'none'))
    for x in range(X+1,-5):
        put(x,9,8,_rep('east'))
    put(X,9,8,STONE)
    put(X,9,9,_rep('north'))
    put(X,9,10,STONE)
    ramp={}
    _ramp(ramp,10,22,dx=-2)
    for (x,y,z),s in ramp.items():
        put(x,y+9,z,s)
    put(-2,31,10,STONE)
    for z in range(11,18):
        put(-2,31,z,STONE if not z%2 else _rep('north',1 if z==17 else 2))
    if (local.keys() & w.keys())-set(replaced):
        raise ValueError('quarter tap clearance')
    # Preserve the first input probe and the last approach to the loop.
    approach=range(X+3,turn-2,2)
    if any(w.get((x+d,0,10))!=_rep('west') for x in approach for d in (0,1)):
        raise ValueError('unexpected approach')
    for x in approach:
        w[x,0,10]=STONE
        w[x+1,0,10]=_rep('west',2)
    for p in replaced:
        del w[p]
    w.update(local)
    return dict(delay=delay,period=clock['period'],cycles=clock['cycles'],
                quarter=True,coarse_rt=8*clock['period'],fixed_rt=turn-X+28,
                fine_rt=trim,trim_cells=len(run)-spare,readers=[[-a,0,9],[-a-2,0,9]],
                entry=[8-a,0,10],counter=[7-a,0,9],
                gate=[-a,0,10],pulse=[7-a,2,9],first_diode=[8-a,2,9])
