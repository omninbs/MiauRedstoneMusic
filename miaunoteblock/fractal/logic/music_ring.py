"""Insert a melody in the actual southbound clock path before its stop gate."""
from .physical import STONE, _put, _rep, _note, _comp, _bulb


def insert(w,score,base,period):
    # z=2 receives the first 1rt repeater. Build up to the turn, then
    # budget the complete return, including the final >=2rt pulse stretcher.
    if period < 64 or not score['Loop']:
        return {}
    common = sorted(score['Loop'].elements())
    odd = sorted(score['A'].elements())
    # Put an alternating spur at the difference tick minus the comparator.
    # Prefer a real shared note as its conductor; a stone also works.
    pairs=[(abs(c[0]-a[0]+1),a,c) for a in odd for c in common
           if base+a[0]>=16 and base+c[0]>=11 and abs(c[0]-a[0]+1)<=16
           and base+max(a[0],c[0])<period*0.65]
    if not pairs:
        return {}
    _,branch,center=min(pairs)
    at=base+branch[0]-1
    track={}; z=3
    def delay(n):
        nonlocal z
        while n:
            d=min(4,n);track[0,0,z]=_rep('north',d);z+=1;n-=d
    sites=[];last=1
    selected={base+center[0]:center,at:None}
    selected[base+center[0]]=center
    for e in common:
        if len(selected)<2 and base+e[0]>=11 and abs(base+e[0]-at)<=8:
            selected.setdefault(base+e[0],e)
    for t,event in sorted(selected.items()):
        delay(t-last);last=t
        if event:
            _note(track,(0,0,z),event[1:]);sites.append((0,0,z,'Loop',event[0]))
        else:
            track[0,0,z]='minecraft:orange_concrete'
        if t==at:
            tap=z
            track[1,0,tap]=_bulb(False);track[2,0,tap]=_comp('west')
            _note(track,(3,0,tap),branch[1:]);sites.append((-3,0,tap,'A',branch[0]))
        z+=1
    delay(2);gate=z
    if gate>36:
        return {}
    # Two westbound repeaters, subtraction and the complete rectangular return.
    remaining=period-last-5
    left=max(6,((remaining+3)//4-gate+6)//2)
    path=[(x,gate,'east') for x in range(-4,-left,-1)]
    path += [(-left,q,'south') for q in range(gate-1,0,-1)]
    path += [(x,0,'west') for x in range(-left+1,0)]
    extra=remaining-len(path)-1
    if extra<0 or extra>len(path)*3-1:
        return {}
    for key in list(w):
        x,y,q=key
        if (x==0 and q>=3) or (x<0 and (q==0 or q>=8 or x<-3)):
            del w[key]
    for key,s in track.items():
        _put(w,key,s)
    for q in range(8,gate):
        _put(w,(-3,0,q),_rep('north').replace('powered=false','powered=true'))
    _put(w,(-3,0,gate),_comp('east').replace('compare,','subtract,'))
    for x in (-1,-2):
        _put(w,(x,0,gate),_rep('east'))
    for x,q in [(0,gate),(-left,gate),(-left,0)]:
        _put(w,(x,0,q),'minecraft:lime_concrete')
    for x,q,side in path:
        minimum=2 if (x,q)==(-1,0) else 1
        d=min(4-minimum,extra);extra-=d
        _put(w,(x,0,q),_rep(side,minimum+d))
    for t,event in selected.items():
        if event:
            score['Loop'][event]-=1
    score['A'][branch]-=1
    return dict(sites=sites,bulb=(-1,0,tap),tap_rt=at,turn=(left,0,gate))
