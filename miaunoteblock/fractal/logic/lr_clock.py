"""LR binary divider, dark at rest. Sample zero only after ripple settles."""
from .physical import STONE,_put,_rep,_bulb,_comp,ripple
from .loop import _dust


def _plan(first):
    for bits in (5,4,3,2):
        intervals=(1<<bits)-1
        # The largest fitting period leaves the smallest fine trim.
        # Eighteen output positions each have three spare settings.
        period=min(150,(first-56)//intervals)
        extra=first-56-intervals*period
        if period>=43 and 0<=extra<=54:
            return bits,period,extra


def trunk(w,first, *, pulse_train=None, compact_output=False):
    plan=_plan(first) if pulse_train is None else (*pulse_train,0)
    if pulse_train is not None and not (2<=plan[0]<=5 and 43<=plan[1]<=150):
        raise ValueError('counter period or bit width out of range')
    if pulse_train is None and (first<400 or not plan):
        from .region_bus import trunk as plain
        return dict(plain(w,first),bulb_edges=[])
    bits,period,extra=plan
    count=1<<bits
    def put(x,z,s): _put(w,(x,0,z),s)
    put(-1,0,_rep('east'));put(-2,0,STONE)
    for z in range(2,25,2):
        put(-2,z-1,_rep('north'));put(-2,z,STONE)
    for x in (-1,0,1): put(x,24,_rep('west'))
    put(2,24,STONE);put(2,25,_rep('north'));put(2,26,STONE)
    put(2,27,_bulb(False));put(2,28,_comp('north'))
    put(2,29,'minecraft:observer[facing=north,powered=false]');put(2,30,STONE)
    # First pulse sets every bit. The last pulse clears the LSB alone,
    # returning all bits to zero. No initially powered block entities.
    for p,s in ripple([(3+2*i,0,26) for i in range(bits)],count-1).items(): _put(w,p,s)
    edges=[[2,0,27,[[13+j*period,j%2==0] for j in range(count)]]]
    for i in range(bits):
        put(3+2*i,27,_comp('north'))
        edges.append([3+2*i,0,26,[[13+j*period+i,k%2==0] for k,j in enumerate(range(0,count,1<<i))]])
    for x in range(3,14):
        put(x,28,_dust(east='side' if x<13 else 'none',west='side' if x>3 else 'none',north='side' if x%2 and x<3+2*bits else 'none',south='side' if x==13 else 'none'))
    put(13,29,_rep('north'))
    sub=_comp('west').replace('compare,','subtract,')
    # A clearance row separates the two sampling arms. Keep a diode at
    # either end, including the two adjustable inputs for direct drive.
    # The zero test still takes 12 rt and the feedback test takes 14 rt
    # (11 and 13 with direct drive). The train already has a 4 rt
    # return, so both of its samples can use full-delay diodes.
    samples=((30,{3:3,6:3,9:3,12:3}),(32,{3:2,6:3,9:3,12:3,14:3}))
    if pulse_train is not None:
        samples=((30,{3:3,7:4,12:4}),(32,{3:1,7:4,11:4,14:4}))
    for z,delays in samples:
        for x in range(3,max(delays)+1):
            put(x,z,_rep('west',delays[x]) if x in delays else _dust(east='side',west='side'))
    put(13,30,sub);put(14,30,_rep('west'));put(15,30,STONE)
    put(15,31,_rep('north',1));put(2,31,_rep('north'));put(2,32,STONE)
    put(15,32,sub)
    # The return has 2*width-12 positions, each carrying at most four rt.
    width=17 if period==43 else max(18,(period-19+48+7)//8)
    put(width,32,STONE);put(width,24,STONE)
    path=[(x,32,'west') for x in range(16,width)]+[(width,z,'south') for z in range(31,24,-1)]+[(x,24,'east') for x in range(width-1,2,-1)]
    def line(path,budget):
        assert len(path)<=budget<=4*len(path)
        spare=budget-len(path)
        for x,z,d in path:
            add=min(3,spare);spare-=add;put(x,z,_rep(d,1+add))
    # Stay clear of the bridge at x=15. A ten-cell straight run on the
    # return can carry its exact budget on fewer than ten diodes.
    tail=path[-10:]
    delay=max(10,period-19-4*(len(path)-10))
    def straight(cells,ticks,dust):
        n=max(2,(ticks+3)//4)
        taps={i*(len(cells)-1)//(n-1) for i in range(n)}
        line([p for i,p in enumerate(cells) if i in taps],ticks)
        for i,(x,z,_) in enumerate(cells):
            if i not in taps: put(x,z,dust)
        return n
    n=straight(tail,delay,_dust(east='side',west='side'))
    rest=period-19-delay
    if pulse_train is not None:
        # Keep both corner diodes and the approach to the stop gate.
        edge=[p for p in path if p[0]==width]
        fixed=[p for p in path[:-10] if p[0]!=width]
        edge_rt=max(len(edge),rest-4*len(fixed))
        line(fixed,rest-edge_rt)
        straight(edge,edge_rt,_dust(north='side',south='side'))
    else:
        line(path[:-10],rest)
    if pulse_train is not None:
        # Take every clock edge at (2,24), not just the final carry.
        # Drive the two sampling gates directly, as in tree_select._divider.
        for z in (27,28,29):
            w[2,0,z]=_rep('north')
        return dict(clock_period=period,clock_count=count)
    put(15,18,STONE);put(2,18,STONE);put(2,16,STONE);put(0,16,STONE)
    out=[(15,z,'south') for z in range(29,18,-1)]+[(x,18,'east') for x in range(14,2,-1)]+[(2,17,'south'),(1,16,'east')]
    # Insulated bridge over the return at z=24.
    for z,h in zip(range(27,20,-1),(0,1,2,2,2,1,0)):
        _put(w,(15,h-1,z),STONE)
        _put(w,(15,h,z),_dust(north='up' if z in (27,26) else 'side',south='up' if z in (21,22) else 'side'))
    out=[cell for cell in out if not 21<=cell[1]<=27]
    # A one-shot output can spend up to 4 rt on each diode. A solid
    # conductor between two collinear diodes needs no supporting block.
    # Keep the two corners, bridge and final isolation diode intact.
    if compact_output:
        omit=min(5,18-(18+extra+3)//4)
        for x in range(4,4+2*omit,2):
            out.remove((x,18,'east'))
            put(x,18,STONE)
    line(out,18+extra)
    return dict(root=[-2,0,16],root_tick=first-10,delay=first-5,taps=[],bulb_edges=edges,
                clock_period=period,clock_count=count,fine_rt=extra,
                fold_repeaters=17+13+len(path)-10+n+len(out))
