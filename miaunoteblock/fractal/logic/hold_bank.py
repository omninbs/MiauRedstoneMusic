"""Finite 2-gt retrigger oscillators tapped from a shared time line."""
from .physical import STONE,_put,_note,_rep,_bulb,_comp
from .loop import _dust
from .program import _line
from .sustain import find_sustains


def oscillator(w,x,z,tone,length):
    def put(a,b,s): _put(w,(x+a,0,z+b),s)
    put(0,1,_bulb(False));put(0,2,_comp('north'))
    put(0,3,'minecraft:observer[facing=north,powered=false]');put(0,4,STONE)
    put(0,5,_dust(north='side',south='side'))
    put(0,6,_rep('north'));put(1,6,_rep('south'))
    put(1,7,_dust(north='side',south='side'))
    _note(w,(x,0,z+7),tone);_note(w,(x+1,0,z+5),tone)
    # Lock the return repeater after an odd number of alternating strikes.
    span=(length+8)//8+1
    put(span,4,STONE);put(span,6,STONE)
    path=[(a,4,'west') for a in range(1,span)]+[(span,5,'north')]+[(a,6,'east') for a in range(span-1,1,-1)]
    spare=length+1-len(path)
    for a,b,side in path:
        d=min(3,spare);spare-=d;put(a,b,_rep(side,d+1))
    assert not spare
    return span


def install(raw,cols,w,sites,bulbs):
    runs=sorted(find_sustains(raw,20),key=lambda r:(r.start,-r.length))
    result=[]
    for z in (-18,-8,2,12):
        x=0;last=(abs(z)//2-4 if z>0 else abs(z)//2-10);edge=0
        for r in runs:
            length=min(63,r.length-(r.length%2==0))
            t=r.start-3; delay=t-last
            if delay<=0 or not all(cols[u][r.tone]>0 for u in range(r.start,r.start+length)): continue
            a=x+1+(delay+3)//4
            if a<=edge+1 or a>49: continue
            if not x:
                sign=1 if z>0 else -1
                for q in range(2 if sign>0 else -6,z+sign,2*sign):
                    if (0,0,q) not in w:
                        _put(w,(0,0,q-sign),_rep('north' if z>0 else 'south'));_put(w,(0,0,q),STONE)
            x=_line(w,x+1,z,delay);_put(w,(x,0,z),STONE)
            edge=x+oscillator(w,x,z,r.tone,length);last=t
            bulbs.append([x,0,z+1,[t]])
            for i in (0,1): sites.append([x+i,0,z+7-i*2,list(range(r.start+i,r.start+length,2))])
            for u in range(r.start,r.start+length): cols[u][r.tone]-=1
            result.append(dict(start=r.start,length=length,tone=r.tone,x=-x,z=z))
    return result
