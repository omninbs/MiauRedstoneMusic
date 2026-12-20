"""LR binary divider, dark at rest. Sample zero only after ripple settles."""
from .physical import STONE,_put,_rep,_bulb,_comp,ripple
from .loop import _dust


def _plan(first):
    for bits in (5,4,3,2):
        for period in range(150,42,-1):
            extra=first-56-((1<<bits)-1)*period
            if 0<=extra<=55: return bits,period,extra


def trunk(w,first):
    plan=_plan(first)
    if first<400 or not plan:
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
    for x in range(3,13): put(x,30,_rep('west',3 if x==3 else 1))
    put(13,30,sub);put(14,30,_rep('west'));put(15,30,STONE)
    put(15,31,_rep('north',1));put(2,31,_rep('north'));put(2,32,STONE)
    for x in range(3,15): put(x,32,_rep('west',2 if x<5 else 1))
    put(15,32,sub)
    # The return has 2*width-12 diodes, each carrying at most four rt.
    width=max(18,(period-19+48+7)//8)
    put(width,32,STONE);put(width,24,STONE)
    path=[(x,32,'west') for x in range(16,width)]+[(width,z,'south') for z in range(31,24,-1)]+[(x,24,'east') for x in range(width-1,2,-1)]
    def line(path,budget):
        assert len(path)<=budget<=4*len(path)
        spare=budget-len(path)
        for x,z,d in path:
            add=min(3,spare);spare-=add;put(x,z,_rep(d,1+add))
    line(path,period-19)
    put(15,18,STONE);put(2,18,STONE);put(2,16,STONE);put(0,16,STONE)
    out=[(15,z,'south') for z in range(29,18,-1)]+[(x,18,'east') for x in range(14,2,-1)]+[(2,17,'south'),(1,16,'east')]
    # Insulated bridge over the return at z=24.
    for z,h in zip(range(27,20,-1),(0,1,2,2,2,1,0)):
        _put(w,(15,h-1,z),STONE)
        _put(w,(15,h,z),_dust(north='up' if z in (27,26) else 'side',south='up' if z in (21,22) else 'side'))
    out=[cell for cell in out if not 21<=cell[1]<=27]
    line(out,18+extra)
    return dict(root=[-2,0,16],root_tick=first-10,delay=first-5,taps=[],bulb_edges=edges,clock_period=period,clock_count=count,fold_repeaters=17+24+len(path)+len(out))
