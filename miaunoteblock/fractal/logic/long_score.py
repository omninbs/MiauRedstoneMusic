"""Four-pass melody with a nested two-way trigger and compact residual."""
from collections import Counter
from math import dist, prod
from re import sub
from .compact_main import build_main
from .physical import _put, _rep, _support, STONE
from .tree_select import X, _ramp, _fold, _divider
from ..render import world_bounds


def _split_ramp(w,z):
    """Tap one glass stair at heights 3 and 7 for the two replay decks."""
    low={}
    _ramp(low,z,4,dx=-2)
    for p,s in low.items():
        x,y,_=p
        if p==(-7,3,z):
            s=s.replace('west=side','west=up')
        _put(w,p,s)
        if x>=-8:
            # The upper tap loses a trunk diode and two lateral cells.
            # Compensate before the replay fork, on the second deck only.
            upper=low[p] if x!=-3 else _rep('west',3)
            _put(w,(x,y+4,z),upper)


def _odd_root_ramp(w,z):
    """Raise the last dust onto the spine and move the exit delay to Z+1."""
    from .loop import _dust
    _ramp(w,z,24,dx=-2)
    del w[-3,24,z]
    _put(w,(-3,23,z),STONE)
    _put(w,(-3,24,z),_dust(east='up',west='side'))
    _put(w,(-2,24,z),'minecraft:glass')
    _put(w,(-2,25,z),_dust(west='side',south='side'))


def _rotate_ramp(state, direction):
    """Turn the whole dust state together with the isolation diodes."""
    if direction==1:
        turn = {'west':'north','east':'south','north':'east','south':'west'}
    elif direction==-1:
        turn = {'west':'south','east':'north','north':'west','south':'east'}
    else:
        raise ValueError('expected a quarter turn')
    return sub('west|east|north|south',lambda m:turn[m[0]],state)


def sparse_counter(w,body,start,h,delay,width,lead,sites,lamps,banks):
    """Separate a pickup from a sparse chord fan at the existing Z=12 tap."""
    from .tree_select import _line_budget
    from .dense_score import compact_tracks
    from .physical import _note
    if body.total()<2:
        raise ValueError('missing counter tail')
    t,i,k = min(body)
    tail = body.copy()
    tail[t,i,k] -= 1
    tail = +tail
    first = min(tail)[0]
    # Z=12 precedes Z=8 by two diodes and bypasses the entry diode.
    pickup = t+delay+3
    count = (pickup+3)//4
    # Three isolation diodes on the climb and one at its exit. Reserve
    # another four ticks of lead for the compact fan above it.
    wait = first+delay-4-4
    if wait<400 or count<2 or count>=width or first==t:
        raise ValueError('sparse counter budget')
    shift = max(0,count+1-17)
    timer,bits = {},[]
    clock = _divider(timer,wait,start+lead-delay,bits,shift)
    for (x,y,z),state in timer.items():
        _put(w,(x-X,h+y,z-2),state)
    lamps.extend([[x-X,h+y,z-2,edges] for x,y,z,edges in bits])
    _put(w,(0,h,8),STONE)
    _put(w,(0,h,16),STONE)
    arm = {}
    _line_budget(arm,[(x,12,'west') for x in range(-1,count-1)],pickup)
    for (x,y,z),state in arm.items():
        _put(w,(x,h+y,z),state)
    _note(w,(count-1,h,12),(i,k))
    sites.append([count-1,h,12,[start+t]])
    banks.append(dict(starts=[start],delay=delay+3,stats=dict(
        layout='early pickup',notes=1,blocks=len(arm)+2+int(i==3))))
    rise = {}
    _ramp(rise,0,4,8)
    for (x,y,z),state in rise.items():
        _put(w,(0,h+y,16-x),_rotate_ramp(state,-1))
    top = h+4
    _put(w,(0,top,8),STONE)
    _put(w,(1,top,8),_rep('west'))
    notes = Counter({(u-first,i,k):n for (u,i,k),n in tail.items()})
    points = []
    rail,_,stats = build_main(notes,width,4,sites=points,layer_pitch=3,
                              tracks=compact_tracks(notes),tight_fan=True)
    for (x,y,z),state in rail.items():
        _put(w,(x+2,top+y,8+z),state)
    sites.extend([[x+2,top+y,8+z,[start+first+t]] for x,y,z,(t,) in points])
    banks.append(dict(starts=[start+first],delay=4,stats=stats,clock=clock,
                      clock_output=[0,h,16],clock_input=[1,h,8],clock_probe=[0,h,15]))


def _shared_delay(w,turn,cut,first,lead,root_y):
    """Split the one-shot return into a long lower trim and an upper tap.

    The fork is a physical dust junction. Choose the shortest upper lead
    that lets the remaining lower row implement the differential delay.
    Times are from the launch, before the common music headroom.
    """
    from .loop import _dust
    from .tree_select import _line_budget
    top=root_y+6
    if not 26<=top<=36 or (top%2 and top!=31):
        raise ValueError('shared clock riser height')
    for fork in range(0,turn-1,2):
        lateral=(fork+8)//2
        # Two stair breaks, upper exit, seven along Z and two along X.
        # The last bus costs 5 rt, followed by a 4 rt music head.
        at=first+lead-9-12-lateral
        lower=cut-14-at
        cells=fork-X-1
        if cells<=lower<=4*cells:
            break
    else:
        raise ValueError('differential delay does not fit')
    # Undo the through-port return and count only the path to this tap.
    delta=5+(turn-fork-1)-(turn-X)
    ticks=at-5-delta
    if ticks+17-2*(turn-X)<400:
        raise ValueError('shared divider has insufficient lead')
    for x in range(fork+1,turn):
        _put(w,(x,0,12),_rep('east'))
    _line_budget(w,[(x,12,'east') for x in range(fork-1,X,-1)],lower)
    _put(w,(fork,0,12),_dust(east='side',west='side',north='up'))
    _put(w,(fork,0,11),'minecraft:glass')
    _put(w,(fork,1,11),_dust(south='side',west='side'))
    for x in range(fork-1,-8,-1):
        _put(w,(x,1,11),_rep('east') if x%2 else STONE)
    # Start above the return, away from the neighbouring vertical wires.
    _put(w,(-8,0,11),'minecraft:glass')
    _put(w,(-8,1,11),_dust(east='side',south='up'))
    for x,lo,hi in ((-8,2,13),(-10,13,24),(-8,24,top)):
        for h in range(lo,hi+1):
            z=12+h%2
            _put(w,(x,h-1,z),'minecraft:glass')
            _put(w,(x,h,z),_dust(north='up' if z==13 and h<hi else 'side',
                                  south='up' if z==12 and h<hi else 'side',
                                  east='side' if (x==-10 and h in (13,24)) or h==top else 'none',
                                  west='side' if (x==-8 and h in (13,24)) else 'none'))
    _put(w,(-9,13,13),_rep('east'))
    _put(w,(-9,24,12),_rep('west'))
    exit_z=12+top%2
    _put(w,(-7,top,exit_z),_rep('west'))
    for z in range(exit_z,27):
        diode=z!=exit_z and (z%2 or z==14 and top%2)
        _put(w,(-6,top,z),_rep('north') if diode else STONE)
    for x in range(-5,-2):
        _put(w,(x,top,26),_rep('west') if x%2 else STONE)
    return ticks,dict(fork_probe=[-fork-1,0,12],lower_probe=[-X-1,0,12],
                      lower_rt=lower,upper_rt=lateral+12,delta_rt=delta)


def delayed_lane(w,body,first,root_y,width,lead,sites,lamps,banks,shared=None):
    """Take the isolated Z=8 tap on the upper spine and wait on a divider.

    The spine reaches the tap at 3+8/2 rt. An input diode, one exit
    diode, a three-diode ramp and six return diodes add another 11 rt.
    """
    from .dense_score import compact_tracks
    from .tree_select import _mirror
    wait = first+lead-18-4
    if wait<400:
        raise ValueError('short pickup needs no extra divider')
    top = root_y+6
    if shared:
        clock,route=shared
        delay=clock['delay']+route['delta_rt']+route['upper_rt']
        control=dict(clock=dict(clock,delay=delay,shared=True,core_rt=clock['delay']),
                     clock_output=[2,top,26],clock_input=[1+X,0,10])
    else:
        control=_lane_divider(w,wait,root_y,lamps)
    for z in range(26,35):
        _put(w,(-2,top,z),STONE if z%2==0 else _rep('north'))
    _put(w,(-1,top,34),_rep('west'))
    notes = Counter({(t-first,i,k):n for (t,i,k),n in body.items()})
    points = []
    rail,_,stats = build_main(notes,width,4,sites=points,layer_pitch=3,
                              tracks=compact_tracks(notes),tight_fan=True)
    for (x,y,z),state in rail.items():
        _put(w,(x,top+y,34-z),_mirror(state))
    sites.extend([[x,top+y,34-z,[first+t]] for x,y,z,(t,) in points])
    banks.append(dict(starts=[first],delay=4,stats=stats,**control))


def _lane_divider(w,wait,root_y,lamps):
    timer = {}
    bits = []
    clock = _divider(timer,wait,8,bits)
    def put(x,z,state):
        _put(w,(x,root_y,z),state)
    for (x,y,z),state in timer.items():
        _put(w,(x-X,y+root_y,z-2),state)
    lamps.extend([[x-X,y+root_y,z-2,edges] for x,y,z,edges in bits])
    put(-1,8,_rep('west'))
    put(0,8,STONE)
    put(0,16,STONE)
    put(0,17,_rep('north'))
    put(0,18,STONE)
    rise = {}
    _ramp(rise,0,6,8)
    for (x,y,z),state in rise.items():
        _put(w,(0,root_y+y,18+x),_rotate_ramp(state,1))
    top = root_y+6
    _put(w,(0,top,26),STONE)
    _put(w,(-1,top,26),_rep('east'))
    return dict(clock=clock,clock_output=[0,root_y,16],clock_input=[1,root_y,8])


def extract(score, period, start):
    if period%2 or period<=0: raise ValueError('expected positive even replay period')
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
    """Lower repeated tones to a four-call port with an eight-call child.

    Find repeated copies in attack order. Only the wiring pass needs their
    ticks. Try each feasible physical program without scanning empty ticks.
    """
    from bisect import bisect_left
    from itertools import combinations, accumulate
    from .content_lr import ContentIndex

    index = ContentIndex(score)
    voices = [{index.ticks[j]:n for j,n in hits}
              for hits in index.postings.values() if len(hits)>=4]
    periods = set()
    for voice in voices:
        if len(voice)<8:
            continue
        for t,u in combinations(voice,2):
            half = u-t
            # Even the shortest child fold needs five diodes including
            # its direct one-tick bypass. A full cycle has eight calls.
            if half+1<5 or 8*half>length or 2*half in periods:
                continue
            if t+7*half in voice and all(t+j*half in voice for j in range(2,7)):
                periods.add(2*half)

    best = None
    for period in sorted(periods):
        half = period//2
        four,eight = Counter(),Counter()
        for voice in voices:
            # A voice contributes min(copy counts) to its common chord.
            shared = {t:min(n,voice[t+period],voice[t+2*period],voice[t+3*period])
                      for t,n in voice.items()
                      if t+period in voice and t+2*period in voice and t+3*period in voice}
            four.update(shared)
            for t,n in shared.items():
                if t+half in shared:
                    eight[t] += min(n,shared[t+half])
        ticks = sorted(four)
        parent = [0,*accumulate(four[t] for t in ticks)]
        child = [0,*accumulate(eight[t] for t in ticks)]
        for j,start in enumerate(ticks):
            if start+4*period>length:
                break
            total = parent[bisect_left(ticks,start+period)]-parent[j]
            sub = child[bisect_left(ticks,start+half)]-child[j]
            if sub and total>2*sub:
                best = max(best or (0,0,0),(3*total+sub,period,start))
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
    timed = bool(dense and dense.replay_clock)
    share = bool(dense and dense.shared_clock)
    if dense and dense.quarter_clock and not share:
        raise ValueError('quarter tap needs the shared clock')
    inset = bool(dense and dense.inset_launch)
    if inset and not (dense.quarter_clock and pack and pack[2]==25):
        raise ValueError('inset launch requires the raised quarter clock layout')
    if share and not (timed and dense.delayed_lane):
        raise ValueError('shared clock needs replay and tail routes')
    if infill:
        middle=infill.expanded()
        if not staggered or infill.start!=0 or not middle<=rest:
            raise ValueError('middle bank outside residual')
        rest=rest-middle
    if dense and dense.delayed_lane:
        from .dense_score import split_demand
        rest,tail,first_tick=split_demand(rest,dense.delayed_lane)
    approach_y, late_y, root_y = pack or (14,18,24)
    sites=[]; lamps=[]; banks=[]
    def put(x,y,z,s): _put(w,(x,y,z),s)
    def block(z): put(X,0,z,STONE)
    def step(z): put(X,0,z-1,_rep('north'));block(z)
    for z in range(2,11,2): step(z)
    # Five approach diodes. Ramp budget leaves slack for later taps.
    if staggered:
        cut=approach.start
        # The approach and overflow share the counter. The outer fold
        # bypasses both; the second pulse must not reach the chorus.
        bypass={}
        _fold(bypass,14,22,start-cut-1,1,1)
        # Start the divider beside the outside turn of the fold. Moving
        # both leads changes the coarse count and fine trim together.
        turn=max(x for x,y,z in bypass)+2 if share else 33
        shift=turn-X
        wait=cut-23
        if share:
            wait,route=_shared_delay(w,turn,cut,first_tick,lead,root_y)
        clock=_divider(w,wait,5,lamps,shift=shift)
        if share:
            clock['split']=route
        for x in range(X+1,turn+1): del w[x,0,18]
        for p,s in bypass.items(): _put(w,p,s)
        put(turn,0,18,STONE); put(turn,0,12,STONE)
        for q in range(13,18): put(turn,0,q,_rep('south'))
        if not share:
            for x in range(X+1,turn): put(x,0,12,_rep('east'))
        block(12);step(14);step(16);block(22)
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
    if not share: step(k+4)
    if infill:
        from .infill import feed
        if timed:
            from .infill import clock_feed
            shift,control = clock_feed(w,infill.gap,min(infill.notes)[0],lead,lamps,
                                       quarter=(clock,turn) if dense.quarter_clock else None)
        else:
            (mx,my,mz),lag = feed(w,infill.gap)
        # Put the last replay fold on the return to the child bank.
        # Its direct path already contributes the bypass delay.
        e=k+2
    else:
        e=pair(k+4,period//2,1);step(e+2)
    def music(body,z,h,arrival,starts,axis=center,fold=None):
        odd=share and body is rest and h==25
        if odd:
            _odd_root_ramp(w,z)
        elif share and z==k+2:
            if h==4: _split_ramp(w,z)
        else:
            _ramp(w,z,h,dx=-2)
        direction=1 if axis>z else -1
        for r,q in enumerate(range(z,axis,direction)):
            if odd and r==0: continue
            if odd and r==1:
                put(-2,h,q,_rep('north',2))
                continue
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

    def bank(body,h,axis,starts,delay,*,replay=False):
        points=[]
        from .packed_main import _tracks
        input_delay = delay
        shared = dense and dense.shared and (body is infill.notes or starts==[start])
        if shared and dense.sparse_clock and starts==[start]:
            return sparse_counter(w,body,start,h,delay,width,lead,sites,lamps,banks)
        if shared:
            from .dense_score import prefix
            lower,early,body,shift=prefix(body,width,delay)
            delay=3
        tracks=_tracks(body,2*body.total()+1) if mined else None
        if dense and dense.trim_ends and body is not rest:
            from .dense_score import compact_tracks
            tracks=compact_tracks(body)
        threshold=0
        if dense:
            if body is rest:
                from .dense_score import bands, delay_tracks
                tracks=delay_tracks(body) if dense.pack_delays else bands(body,dense.span,dense.phase)
                threshold=dense.threshold
            elif body is late.notes and width<60:
                threshold=64
        fork = bool(dense and dense.late_fork and body is rest)
        raised = bool(dense and dense.shared_deck)
        reach = (12 if timed else 10) if fork else 0
        if raised and (shared or replay or body is first.notes):
            reach = 4
        elif raised and (body is approach.notes or body is late.notes):
            reach = (6 if body is approach.notes else 4) if timed else 3
            if inset and body is late.notes:
                reach = 0
        blocks,_,m=build_main(body,width,delay,sites=points,layer_pitch=3,tracks=tracks,
                              fold_wait=threshold, narrow=bool(pack and body is first.notes),
                              tight_fan=fork or (raised and shared) or replay,late_fork=fork,overhang=reach,
                              shared_deck=raised and (shared or replay))
        if replay and 'deck_tap' in m:
            u,v,q=m.pop('deck_tap')
            m['deck_output']=[1-u,h+v,axis+q]
        if shared:
            if 'deck_tap' in m:
                u,v,q=m.pop('deck_tap')
                m['deck_output']=[1-u,h+3+v,axis+q]
                m['shared_rt']+=input_delay+shift-delay
                m['pickup_boxes']+=len(early)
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
        music(sub,e if share else e+2,8,tick+2 if share else tick+1,
              [start+period*j//2 for j in range(8)],26,period//2)
        if timed:
            notes = Counter({(t-shift,i,k):n for (t,i,k),n in infill.notes.items()})
            bank(notes,35,8,[shift,shift+infill.gap],3,replay=True)
            banks[-1].update(control)
        else:
            bank(infill.notes,my,mz,[0,infill.gap],lead-lag)
    else:
        music(sub,e+2,8,tick+3,[start+period*j//2 for j in range(8)],26 if mined else center)
    if mined:
        music(first.notes,2,4,1,[0,first.gap],18,first.gap)
        if staggered:
            music(approach.notes,20,approach_y,cut-10,[cut,cut+approach.gap],20)
            music(late.notes,j+2,late_y,start-10,[start,start+period],26)
            excess=Counter({(t+cut-start,i,k):n for (t,i,k),n in overflow.items()})
            extra_height = 6 if inset else (2 if dense and dense.sparse_clock else 0)
            music(excess,24,late_y+extra_height,start-13,[start],8)
        else:
            music(late.notes,j+2,14,start-11,[start,start+period],26)
        if dense and dense.delayed_lane:
            delayed_lane(w,tail,first_tick,root_y,width,lead,sites,lamps,banks,
                         (clock,route) if share else None)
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
    lever,entry=_central_launch(launch,width//2+14-(4 if timed else 0),floor-launch_y,splitter=False)
    if inset:
        # Move the corner diode one cell around the bend.
        del launch[2,0,0]
        launch[3,0,0]=_wire('east','north')
    for (x,y,z),s in launch.items(): put(x-14,y+launch_y,z+center,s)
    lever=(lever[0]-14,floor,center)
    y=0
    low = 3 if inset else 2
    climbs = set(range(low,low+6)) | set(range(11,11+launch_y-6))
    # The top step requires dust on the landing before the next diode.
    # On a 26-block music deck the last rise is at q=18.
    upper_diode = max(19, max(climbs)+2)
    diodes = (1,2,10,upper_diode,center-1) if inset else (1,10,upper_diode)
    for q in range(center):
        if not q: state=STONE
        elif q in diodes: state=_rep('south')
        else:
            climb=q in climbs
            state=_wire('north','south',up='south' if climb else None)
        put(X-1 if inset else X-2,y,q,state)
        if q in climbs: y+=1
    if inset:
        # The second diode at the foot prevents the first clock tap from
        # feeding the descent back through its adjacent powered block.
        from .loop import _dust
        w[X,0,0]=_dust(west='side',south='side',east='side')
    else:
        put(X-1,0,0,_rep('west'))
    extra=entry+8-2
    for lamp in lamps:
        for edge in lamp[3]: edge[0]+=extra
    _support(w)
    if dense and dense.shared_deck:
        # Insulate the launch wire only where its support is adjacent to
        # a note. The horizontal dust still has a full glass top face.
        neighbours={(x+dx,y,z+dz) for x,y,z,_ in sites
                    for dx,dz in ((1,0),(-1,0),(0,1),(0,-1))}
        for (x,y,z),state in launch.items():
            p=(x-14,y+launch_y-1,z+center)
            if 'redstone_wire' in state and p in neighbours and w.get(p)==STONE:
                w[p]='minecraft:glass'
    ear=(lever[0]+1,floor+1.12,center)
    # Place the lever before the observing face in increasing X paste order.
    w={(-x,y,z):s.replace('east','TMP').replace('west','east').replace('TMP','west')
       for (x,y,z),s in w.items()}
    for p in sites+lamps: p[0]*=-1
    for bank_info in banks:
        if 'clock_input' in bank_info:
            bank_info['clock_input'][0] *= -1
    lever=(-lever[0],*lever[1:])
    ear=(-ear[0],*ear[1:])
    radius=max(dist(ear,p[:3]) for p in sites)
    size=world_bounds(w)['size']
    return w,dict(size=size,volume=prod(size),blocks=len(w),radius=radius,ear=ear,
                  lever=lever,sound_lead_gt=1+extra+2*lead,notes=score.total(),length=length,
                  banks=banks,clock=clock,sites=sites,bulbs=lamps,period=period,start=start)
