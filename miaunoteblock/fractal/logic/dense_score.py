"""Dense linear placement: preserve complete chords within a time band.

Balancing every individual note spreads short waits over every row. Rotate
only at band boundaries instead; this leaves long, foldable silent runs on
other rows. A chord wider than three slots spills to the neighbouring lane.
"""
from dataclasses import dataclass
from .frequent import roll


def bands(body, span, phase=0):
    if span<=0: raise ValueError('positive band length required')
    columns=roll(body)
    count=max(((c.total()+2)//3 for c in columns.values()),default=0)
    rows=[[] for _ in range(count)]
    for t,col in sorted(columns.items()):
        tones=sorted(col.elements())
        first=(t+phase)//span
        for i in range(0,len(tones),3):
            rows[(first+i//3)%count].append((t,tones[i:i+3]))
    return sorted(rows,key=lambda r:r[0][0])


@dataclass(frozen=True)
class Density:
    span: int = 320
    threshold: int = 80
    phase: int = 0
    shared: bool = True
    # (approach, replay, residual) heights; empty keeps the legacy stack.
    stack: tuple = ()


def prefix(body,width,delay):
    """Delay two voices just once before the fan, using four rows at pitch 2.

    A single early attack can sit in the outward leg before the fork.
    Return outside the music on x=-2 and re-enter the original axis at y=3.
    """
    from .physical import STONE, _note, _put, _rep, _support
    from .reference_main import _wire
    from .tree_select import _line_budget
    from collections import Counter
    w={}; points=[]; path=[]
    corners=[(0,0),(width,0),(width,-2),(3,-2),(3,-4),(width,-4),(width,-6),(-2,-6)]
    # Share the long silent interval after a single pickup. Fold two more
    # rows into the unused positive-Z pocket before splitting the voices.
    ticks = sorted(t for t,_,_ in body.elements())
    if len(ticks)>1 and ticks[0]+delay<4*width-8 and ticks[1]+delay>20*width:
        end=min(width-2,(ticks[1]+delay+23)//24+1)
        if end>8 and ticks[0]+delay<4*end-8:
            corners=[(0,0),(end,0),(end,2),(3,2),(3,4),(end+2,4),
                     (end+2,-2),(3,-2),(3,-4),(end,-4),(end,-6),(-2,-6)]
    for x,z in corners: _put(w,(x,0,z),STONE)
    for (x,z),(u,q) in zip(corners,corners[1:]):
        if z==q:
            dx=1 if u>x else -1
            path.extend((j,z,'west' if dx>0 else 'east') for j in range(x+dx,u,dx))
        else:
            step=1 if q>z else -1
            path.extend((x,j,'north' if step>0 else 'south') for j in range(z+step,q,step))
    remaining=body.copy()
    early=0
    if not body: raise ValueError('empty delay bank')
    t,i,k=min(body)
    if t+delay<4*width-8:
        early=t+delay
        j=(early+3)//4
        if j<1 or j+1>=width: raise ValueError('early attack lacks isolation')
        _line_budget(w,path[:j],early)
        _note(w,(j+1,0,0),(i,k));points.append([j+1,0,0,[t]])
        remaining[t,i,k]-=1; remaining=+remaining
        path=path[j+1:]
    if not remaining: raise ValueError('empty fan')
    # Two final diodes: one into the top corner and one into the bank.
    wait=min(4*len(path),min(remaining)[0]+delay-early-5)
    _line_budget(w,path,wait)
    for z,h in ((-5,0),(-4,1),(-3,2),(-2,3)):
        _put(w,(-2,h-1,z),'minecraft:glass')
        _put(w,(-2,h,z),_wire('north','south',up='south' if h<3 else None))
    _put(w,(-2,3,-1),_rep('north'));_put(w,(-2,3,0),STONE)
    _put(w,(-1,3,0),_rep('west'))
    shift=early+wait+2-delay+3
    tail=Counter({(t-shift,i,k):n for (t,i,k),n in remaining.items()})
    return _support(w),points,tail,shift
