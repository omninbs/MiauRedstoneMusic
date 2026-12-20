"""Three-wide shared melody with lateral copper insertions."""
from .physical import STONE,_put,_note,_bulb,_comp,_rep,_support
from .program import _line
from .piano_conv import multiscale


def route(w,z,gap):
    span=(gap+7)//8+3
    path=[(2,q,'south') for q in (-1,-2,-3)]
    path.extend((a,-4,'west') for a in range(3,span))
    path.append((span,-3,'north'))
    path.extend((a,-2,'east') for a in range(span-1,4,-1))
    path.append((4,-1,'north'))
    spare=gap+4-len(path)
    assert 0<=spare<=3*len(path)
    for a,q in [(2,0),(2,-4),(span,-4),(span,-2),(4,-2)]:
        _put(w,(a,0,z+q),STONE)
    for a in (1,3): _put(w,(a,0,z),_rep('west',4))
    for a,q,side in path:
        d=min(3,spare);spare-=d
        _put(w,(a,0,z+q),_rep(side,1+d))


from .phrases import regions, phrase


def delayed(cols,stop):
    from heapq import nlargest
    best=None
    for _,first,gap in nlargest(48,(r for r in regions(cols,stop) if 60<=r[1]<=840),key=lambda r:r[0]-r[1]/180-r[2]/100):
        trial=fit(cols,first,stop,[gap])
        if trial:
            rank=trial[0][0]-first/16
            if best is None or rank>best[0]: best=rank,first,trial
    return best


def feeder(w,first):
    # Fan z=24 arrives at tick 8. Two switchbacks enter the splitter from +z.
    runs=2 if first<=410 else 4
    origin=16+2*runs
    delay=first-origin//2
    span=(delay+4*runs-1)//(4*runs)
    cells=[(1,origin,'west'),(2,origin,'west')]
    for j in range(runs):
        z=origin-2*j
        for x in range(3,3+span): cells.append((x,z,'east' if j%2 else 'west'))
        end=2 if j%2 else span+3
        _put(w,(end,0,z),STONE);_put(w,(end,0,z-2),STONE)
        cells.append((end,z-1,'south'))
    cells.append((2,15,'south'))
    spare=delay-len(cells)
    assert 0<=spare<=3*len(cells)
    for x,z,side in cells:
        d=min(3,spare);spare-=d
        _put(w,(x,0,z),_rep(side,1+d))


def fit(cols,first,stop,gaps=None):
    best=None
    for gap in (multiscale(cols,first,stop) if gaps is None else gaps):
        end=min(stop-gap,first+gap,first+145)
        # Zero-shift intersection of the two piano-roll patches.
        common=dict(phrase(cols,first,end,gap))
        w={(2,0,0):STONE};sites=[];bulbs=[];joins=[];last=first;x=3
        for t,row in common.items():
            if not row: continue
            a=x+(t-last+3)//4
            if a>48: break
            _line(w,x,0,t-last);x=a+1;last=t
            slots=(0,1) if a==(gap+7)//8+1 else (0,-1,1)
            for dz,tone in zip(slots,sorted(row.elements())):
                _note(w,(a,0,dz),tone);sites.append([a,0,dz,[t,t+gap],tone])
        if len(common)<4 or len({row[3][0] for row in sites})!=len(common): continue
        from .lr_insert import insert
        # Difference notes must belong to this pair, never to a later phrase.
        insert(w,sites,bulbs,joins,cols,gap,first,last+gap+1)
        saved=sum(len(row[3])==2 for row in sites)
        key=(saved*10+len(bulbs)*6-gap//5-x,saved)
        if best is None or key>best[0]: best=key,_support(w),sites,bulbs,joins,gap,'insert' if bulbs else 'shared'
    return best
