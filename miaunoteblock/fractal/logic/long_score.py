"""Four-pass melody with a nested two-way trigger and compact residual."""
from collections import Counter
from math import dist, prod
from .compact_main import build_main
from .physical import _put, _rep, _support, STONE
from .tree_select import X, _ramp, _fold, _divider
from ..render import world_bounds


def extract(score, period, start):
    if period%2 or period<32: raise ValueError('expected even replay period')
    half=period//2
    passes=[Counter({(t-u,i,k):n for (t,i,k),n in score.items() if u<=t<u+period})
            for u in range(start,start+4*period,period)]
    shared=passes[0]&passes[1]&passes[2]&passes[3]
    sub=Counter({(t,i,k):min(n,shared[t+half,i,k]) for (t,i,k),n in shared.items()
                 if t<half and shared[t+half,i,k]})
    parent=shared-sub-Counter({(t+half,i,k):n for (t,i,k),n in sub.items()})
    rest=score.copy()
    for j in range(4):
        for (t,i,k),n in shared.items(): rest[start+j*period+t,i,k]-=n
    return +rest,parent,sub


def search(score,length):
    masks={}
    for (t,i,k),n in score.items():
        for j in range(n): masks[i,k,j]=masks.get((i,k,j),0)|(1<<t)
    # Bound each period's gain using fourfold time autocorrelation.
    best=None
    for period in range(64,length//4+1,2):
        runs=[]
        for bits in masks.values():
            pair=bits&(bits>>period)
            runs.append(pair&(pair>>(2*period)))
        if best and 4*sum(v.bit_count() for v in runs)<=best[0]: continue
        columns=Counter()
        for bits in runs:
            while bits:
                low=bits&-bits;columns[low.bit_length()-1]+=1;bits-=low
        limit=length-4*period
        total=sum(columns[t] for t in range(limit+1,limit+period+1))
        for start in range(limit,-1,-1):
            total+=columns[start]-columns[start+period]
            if not columns[start] or (best and 3*total+total//2<=best[0]): continue
            _,parent,sub=extract(score,period,start)
            if parent and sub:
                best=max(best or (0,0,0),(3*total+sub.total(),period,start))
    if not best: raise ValueError('no nested repeated phrase')
    return best[1:]


def render(score,length,period,start,width=54,lead=26,*,mined=None,infill=None,dense=None):
    if dense and (not infill or not mined or len(mined)!=10):
        raise ValueError('dense layout requires the staggered replay banks')
    staggered = mined and len(mined)==10
    if staggered:
        period,start,rest,parent,sub,first,late,approach,overflow,audit=mined
    elif mined:
        period,start,rest,parent,sub,first,late,audit=mined
    else:
        rest,parent,sub=extract(score,period,start)
    w={(X,0,0):STONE}
    center=26 if staggered else 20
    pack = dense and dense.stack
    approach_y, late_y, root_y = pack or (14,18,24)
    sites=[]; lamps=[]; banks=[]
    def put(x,y,z,s): _put(w,(x,y,z),s)
    def block(z): put(X,0,z,STONE)
    def step(z): put(X,0,z-1,_rep('north'));block(z)
    for z in range(2,11,2): step(z)
    # Five approach diodes. Ramp budget leaves slack for later taps.
    if staggered:
        cut=approach.start
        # Keep a diode after the output stone. Replace 43 return diodes
        # by 5 north and 42 west, then delay only the chorus branch.
        clock=_divider(w,cut-23,5,lamps,shift=43)
        for x in range(X+1,34): del w[x,0,18]
        put(33,0,18,STONE); put(33,0,12,STONE)
        for q in range(13,18): put(33,0,q,_rep('south'))
        for x in range(X+1,33): put(x,0,12,_rep('east'))
        block(12);step(14);step(16);block(22)
        # The approach and overflow share the counter. The outer fold
        # bypasses both; the second pulse must not reach the chorus.
        _fold(w,14,22,start-cut-1,1,1)
    else:
        block(18)
        clock=_divider(w,start-5-14,5,lamps,shift=3 if mined else 0)
    tick=start-14
    def pair(z,delay,n):
        end=z+4*n-2
        for q in range(z+1,end): put(X,0,q,_rep('north'))
        block(end); _fold(w,z,end,delay+end-z-1,n,1)
        return end
    if staggered:
        pair(16,approach.gap,1);step(20)
        step(24);step(26)
        tick+=1
        j=pair(26,period,1)
    else:
        step(20);j=pair(20,period,1)
    step(j+2)
    if mined:
        step(j+4)  # isolated tap before the 2*period return
        tick+=1
    k=pair(j+(4 if mined else 2),2*period,2);step(k+2)
    tick+=1+1+1+5+1
    step(k+4)
    if infill:
        from .infill import feed
        if not staggered or infill.start != 0 or not infill.expanded() <= rest:
            raise ValueError('middle bank outside residual')
        rest = rest - infill.expanded()
        (mx,my,mz),lag = feed(w,infill.gap)
        # Put the last replay fold on the return to the child bank.
        # Its direct path already contributes the bypass delay.
        e=k+2
    else:
        e=pair(k+4,period//2,1);step(e+2)
    def music(body,z,h,arrival,starts,axis=center,fold=None):
        _ramp(w,z,h,dx=-2)
        direction=1 if axis>z else -1
        for r,q in enumerate(range(z,axis,direction)):
            put(-2,h,q,STONE if r%2==0 else _rep('north' if direction==1 else 'south'))
        if fold:
            from .tree_select import _mirror
            path={}
            pairs=2 if direction>0 else 1
            span=4*pairs-2
            if abs(axis-z)<span+2: raise ValueError('fold lacks isolation')
            _fold(path,0,span,fold+span//2,pairs,1)
            # Slide the replay timer along the existing direct bus. Both taps
            # move together, so the musical delay stays unchanged.
            offset = 4 if pack and direction < 0 else 0
            if offset + span + 2 > abs(axis-z): raise ValueError('timer clearance')
            for (x,y,q),s in path.items():
                put(x-X-2,y+h,z+direction*(q+offset),s if direction>0 else _mirror(s))
        put(-2,h,axis,STONE)
        put(-1,h,axis,_rep('west'))
        bank(body,h,axis,starts,lead+starts[0]-arrival-4-abs(z-axis)//2)

    def bank(body,h,axis,starts,delay):
        points=[]
        from .packed_main import _tracks
        input_delay = delay
        shared = dense and dense.shared and (body is infill.notes or starts==[start])
        if shared:
            from .dense_score import prefix
            lower,early,body,shift=prefix(body,width,delay)
            delay=3
        tracks=_tracks(body,2*body.total()+1) if mined else None
        threshold=0
        if dense:
            if body is rest:
                from .dense_score import bands
                tracks=bands(body,dense.span,dense.phase)
                threshold=dense.threshold
            elif body is late.notes and width<60:
                threshold=64
        blocks,_,m=build_main(body,width,delay,sites=points,layer_pitch=3,tracks=tracks,
                              fold_wait=threshold, narrow=bool(pack and body is first.notes))
        if shared:
            for (x,y,z),state in blocks.items(): _put(lower,(x,y+3,z),state)
            blocks=lower
            points=early+[[x,y+3,z,[t+shift for t in ts]] for x,y,z,ts in points]
            bounds=world_bounds(blocks)
            m.update(shared_ticks=shift,notes=len(points),size=bounds['size'],
                     blocks=len(blocks),volume=bounds['volume'],singles=m['singles']+len(early))
            delay=input_delay
        # Keep the third lane on the far side of the central aisle so
        # the two overflow lanes fit beside it instead of over the music.
        if staggered and (body is rest or body is late.notes):
            from .tree_select import _mirror
            blocks={(x,y,-q):_mirror(state) for (x,y,q),state in blocks.items()}
            for point in points: point[2]*=-1
        for (a,b,c),s in blocks.items(): put(a,b+h,c+axis,s)
        for a,b,c,ts in points: sites.append([a,b+h,c+axis,[u+ts[0] for u in starts]])
        banks.append(dict(starts=starts,delay=delay,stats=m))
    music(parent,k+2,4,tick,[start+period*j for j in range(4)],30 if mined else center)
    if infill:
        music(sub,e+2,8,tick+1,[start+period*j//2 for j in range(8)],26,period//2)
        bank(infill.notes,my,mz,[0,infill.gap],lead-lag)
    else:
        music(sub,e+2,8,tick+3,[start+period*j//2 for j in range(8)],26 if mined else center)
    if mined:
        music(first.notes,2,4,1,[0,first.gap],18,first.gap)
        if staggered:
            music(approach.notes,20,approach_y,cut-10,[cut,cut+approach.gap],20)
            music(late.notes,j+2,late_y,start-10,[start,start+period],26)
            excess=Counter({(t+cut-start,i,k):n for (t,i,k),n in overflow.items()})
            music(excess,24,late_y,start-13,[start],8)
        else:
            music(late.notes,j+2,14,start-11,[start,start+period],26)
        music(rest,0,root_y,0,[0])
    else:
        music(rest,0,12,0,[0])
    # The listener launches from the central aisle. A descending dust stair
    # runs outside the timer; the last diode isolates it from the start block.
    from .phase20 import _central_launch
    from .reference_main import _wire
    launch={}
    floor=(max(y for _,y,_,_ in sites)+4)//2-1
    launch_y = root_y-12 if pack else 12
    lever,entry=_central_launch(launch,width//2+14,floor-launch_y,splitter=False)
    for (x,y,z),s in launch.items(): put(x-14,y+launch_y,z+center,s)
    lever=(lever[0]-14,floor,center)
    y=0
    climbs = set(range(2,8)) | set(range(11,11+launch_y-6))
    for q in range(center):
        if not q: state=STONE
        elif q in (1,10,19): state=_rep('south')
        else:
            climb=q in climbs
            state=_wire('north','south',up='south' if climb else None)
        put(X-2,y,q,state)
        if q in climbs: y+=1
    put(X-1,0,0,_rep('west'))
    extra=entry+8-2
    for lamp in lamps:
        for edge in lamp[3]: edge[0]+=extra
    _support(w)
    ear=(lever[0]+1,floor+1.12,center)
    # Place the lever before the observing face in increasing X paste order.
    w={(-x,y,z):s.replace('east','TMP').replace('west','east').replace('TMP','west')
       for (x,y,z),s in w.items()}
    for p in sites+lamps: p[0]*=-1
    lever=(-lever[0],*lever[1:])
    ear=(-ear[0],*ear[1:])
    radius=max(dist(ear,p[:3]) for p in sites)
    size=world_bounds(w)['size']
    return w,dict(size=size,volume=prod(size),blocks=len(w),radius=radius,ear=ear,
                  lever=lever,sound_lead_gt=1+extra+2*lead,notes=score.total(),length=length,
                  banks=banks,clock=clock,sites=sites,bulbs=lamps,period=period,start=start)
