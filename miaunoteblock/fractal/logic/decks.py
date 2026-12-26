"""Paired melodic loops with a physical A-only return and matched A/B joins."""
from collections import Counter, defaultdict
from math import dist
from .physical import STONE, _put, _support, _rep, _note
from .fork_cell import cell
from .program import _line
from .native_lr import route_ring
from .reference_main import build_main
from .feed import pair
from math import prod
from .phase20 import _central_launch
from ..nbs import pynbs
from ..render import world_bounds


def topology(sites, forks):
    """Classify the *placed* shared notes, not the intended template."""
    common = [times[0] for _,_,_,times,_ in sites if len(times)==2]
    if not common:
        return 'choice'
    if len(forks)>1 and any(not any(a<t<b for t in common)
                            for a,b in zip(forks,forks[1:])):
        return 'adjacent'
    if min(common)>forks[0]:
        return 'front'
    if max(common)<forks[-1]:
        return 'rear'
    return 'multiple_middle' if len(forks)>1 else 'middle'


def lane(columns, start, gap, forks, shape, limit, feed=False):
    # The first fork's A note is also the driver of the feedback line.
    w={(2,0,0):'minecraft:lime_concrete'}
    sites=[]; bulbs=[]; joins=[]
    x=3; last=start; back=None
    def shared(t):
        nonlocal x,last
        chord=columns[t]&columns[t+gap]
        if not chord or t<=last: return
        if shape=='front' and t<forks[0]: return
        if shape=='rear' and t>forks[-1]: return
        x=_line(w,x,0,t-last)
        for z,tone in zip((0,1,-1),sorted(chord.elements())):
            _note(w,(x,0,z),tone);sites.append([x,0,z,[t,t+gap],tone])
        x+=1; last=t
    for f in forks:
        for t in range(last+1,f-7):
            shared(t)
        if f-7<=last: raise ValueError('fork gap')
        x=_line(w,x,0,f-7-last)
        a=min(columns[f]-columns[f+gap]); b=min(columns[f+gap]-columns[f])
        piece,m=cell(a,b)
        for (u,y,z),s in piece.items(): _put(w,(x+u,y,z),s)
        for key,tick,tone in [('a_pos',f,a),('b_pos',f+gap,b)]:
            u,y,z=m[key];sites.append([x+u,y,z,[tick],tone])
        bulbs.append([x+1,0,0,[f-7,f-7+gap]])
        joins.append((x+4,f+3))
        if back is None: back=x+4,f
        x+=5;last=f+3
    for t in range(last+1,min(start+gap,limit)):
        if x+(t-last+3)//4>=48: break
        shared(t)
    if feed:
        if x>47: raise ValueError("route budget")
        return _support(w),sites,bulbs,joins
    u,f=back
    path=[(u,-5,'south')]+[(a,-6,'east') for a in range(u-1,2,-1)]+[(2,z,'north') for z in range(-5,0)]
    _put(w,(u,0,-6),STONE);_put(w,(2,0,-6),STONE)
    extra=gap-(f-start)-len(path)
    if not 0<=extra<=3*len(path) or x>50: raise ValueError('route budget')
    for a,z,side in path:
        d=min(extra,3);extra-=d;_put(w,(a,0,z),_rep(side,1+d))
    return _support(w),sites,bulbs,joins


def candidates(columns,first,stop,mode='multi'):
    from .piano_conv import periods, multiscale
    gaps = (64,72,80,96,112,128,48,56,60,88,100) if mode=='fixed' else (
        periods if mode=='single' else multiscale)(columns,first,stop)
    for gap in gaps:
        same=[];diff=[]
        for t in range(first,min(stop-gap,first+143)):
            a,b=columns[t],columns[t+gap]
            if a&b: same.append(t)
            if a-b and b-a: diff.append(t)
        for f in diff:
            if not 17<=f-first<=gap-15: continue
            seconds=[g for g in diff if f+12<=g<=f+48 and any(f+3<t<g-7 for t in same)]
            for forks in [[f]]+[[f,g] for g in seconds[::4]]:
                end=min(first+gap,first+105,stop-gap)
                if forks[-1]>=end: continue
                if not any(first<t<end and all(t<g-7 or t>g+3 for g in forks) for t in same): continue
                yield gap,forks,end


SHAPES=('multiple_middle','middle','front','rear')


def folded_link(w,u,z,delay):
    """Four extra switchbacks from previous B output at z-17 to next input at z."""
    # First westward run, four alternating runs, six final repeaters and input.
    extra=max(0,(delay+3)//4-(u+10))
    span=max(2,(extra+3)//4)
    cells=[(u,z-16,'north')]
    corners=[(u,z-15)]
    cells.extend((i,z-15,'east') for i in range(u-1,1,-1))
    for k in range(4):
        q=z-15+2*k
        x=1 if k%2==0 else span+2
        corners.extend([(x,q),(x,q+2)])
        cells.append((x,q+1,'north'))
        cells.extend((i,q+2,'west' if k%2==0 else 'east') for i in
                     (range(2,span+2) if k%2==0 else range(span+1,1,-1)))
    corners.extend([(1,z-7),(1,z)])
    cells.extend((1,q,'north') for q in range(z-6,z))
    cells.append((2,z,'west'))
    spare=delay-len(cells)
    if not 0<=spare<=3*len(cells): raise ValueError('link delay')
    for x,q in corners: _put(w,(x,0,q),'minecraft:cyan_concrete')
    for x,q,side in cells:
        d=min(3,spare);spare-=d
        _put(w,(x,0,q),_rep(side,1+d))
    return len(cells)


def compile_decks(path,width=48,count=4,*,order=SHAPES,late=None,mode='joint'):
    from ..nbs import normalize_note_key
    raw=pynbs.read(str(path));cols=defaultdict(Counter); warnings=[]
    for n in raw.notes:
        if not 0 <= int(n.instrument) < 20:
            warnings.append(dict(kind='unsupported-instrument', instrument=int(n.instrument), tick=int(n.tick)))
            continue
        key, folded = normalize_note_key(n.key)
        if folded:
            warnings.append(dict(kind='pitch-folded', instrument=int(n.instrument), tick=int(n.tick),
                                 original=int(n.key), normalized=key))
        cols[n.tick][n.instrument,key]+=1
    stop=max(cols)+1
    w={}; sites=[];bulbs=[];modules=[]
    level=4;route=route_ring(w,level,'rule90');w[0,0,0]=STONE
    lead=route+4
    # The input fan grows on either side of the launch trunk. Each pair of
    # blocks advances one tick. Delay before a fork is itself musical.
    holds=[]
    if mode=='joint':
        from .hold_bank import joint_bank
        # The middle bank taps the upper fan. Replace its second return
        # diode by a conductor so the lower bank can read it from the west.
        middle={}
        upper=route_ring(middle,4,'rule90')
        middle[0,0,-2]=middle[0,0,0]=STONE
        offset=upper-4  # tap at rt 7 replaces the original rt 1 input
        holds=joint_bank(raw,cols,middle,sites,bulbs,lead+offset)
        if holds:
            level+=4
            lead+=offset
            route+=offset
            for (a,y,q),block in middle.items(): _put(w,(a,y+4,q),block)
    if mode=='hold':
        from .hold_bank import install
        holds=install(raw,cols,w,sites,bulbs)
        count=0
    next_start={}
    feed=mode=='joint' and late is None
    lanes=[(6,3),(-18,3),(18,9),(-6,-3)] if feed else [(6,3),(-22,5),(26 if late else 18,9),(-10,-1)]
    bus=None
    plan=None
    base=w
    lower={}
    if feed:
        from . import inline_lr,region_bus
        lanes=[(z,z//2 if z>0 else (-z-4)//2-4) for z in (-6,-12,-18,14,8,2)]
        delayed_row=False
    early_bus=None
    clocks=[]
    for index,(z,fan) in enumerate(lanes[:count]+(lanes[3:] if feed and count>=6 else [])):
        dy=-4 if index>=6 else 0
        if index==6:
            if not bus: break
            match=region_bus.tail_match(cols,stop,max(stop,raw.header.song_length))
            if not match or match[1]<66: break
            region_bus.share_period(base,bus,modules)
            early_bus,bus,plan=bus,None,None
            base[0,0,-2]=STONE
            base[0,0,-1]=_rep('north',3)
            route_ring(lower,4,'rule90'); lower[0,0,0]=STONE
            w=lower
        folded=bool(late and z==26)
        shift=int(z in next_start)
        if feed:
            shift=2
            first=fan+4
        elif shift:
            u,time=next_start[z]
            first=late if folded else time+4*(u+6)
        else:
            first=route+fan+4-lead
        best=inline_lr.fit(cols,first,stop) if feed else None
        if feed and z==14:
            if not dy: match=inline_lr.delayed(cols,stop)
            if match:
                _,first,best=match
                delayed_row=True
        elif feed and bus:
            if z==8 and count>=6:
                plan=region_bus.cluster(cols,stop,bus['taps'][0]['first'])
            match=plan[z] if plan else region_bus.next_patch(cols,stop,bus['taps'][-1]['first'])
            if not match: continue
            first,best=match
        shape=order[len(modules)%len(order)]
        for gap,forks,end in (() if feed else candidates(cols,first,stop,mode)):
            if len(forks)!=(2 if shape=='multiple_middle' else 1): continue
            try: piece,s,b,j=lane(cols,first,gap,forks,shape,end,feed)
            except ValueError as exc:
                if str(exc) not in ('route budget','fork gap'): raise
                continue
            kind=topology(s,forks)
            cost=len(piece); saved=len(s)-2*len(j)
            link=2*(j[-1][0]+shift+6) if len(modules)<2 and len(modules)+2<count else 0
            rank=(kind==shape,12*saved-cost-gap//2 if feed else 5*saved+2*len(s)-cost-link,-cost)
            if not best or rank>best[0]: best=rank,piece,s,b,j,gap,kind
        if not best:
            # Failure on an early lane must not suppress later independent taps.
            if feed and z<0: continue
            break
        rank,piece,s,b,j,gap,kind=best
        direction=1 if z>0 else -1
        source=0 if z>0 else -4
        target=0 if feed and delayed_row else z
        for a in range(source+2*direction,target+direction,2*direction):
            if (0,0,a) not in w:
                _put(w,(0,0,a-direction),_rep('north' if direction>0 else 'south',4 if dy else 1))
                _put(w,(0,0,a),STONE)
        if feed:
            inline_lr.route(w,z,gap)
            if delayed_row:
                if not bus:
                    offset=6 if dy else 0
                    from .lr_clock import trunk
                    bus=trunk(w,first-offset)
                    for a,_,q,edges in bus.pop('bulb_edges'):
                        clocks.append([a,dy,q,[(t+offset,lit) for t,lit in edges]])
                    bus['root_tick']+=offset
                    bus['y']=dy
                if not plan or z!=8:
                    region_bus.tap(w,bus,z,first)
            # A powered U-turn also excites a touching passive side note.
            # Return that voice to the unassigned score regardless of lane order.
            for event in sites.copy():
                a,y,q,times=event
                if y==dy and q==z-5 and a==(gap+7)//8+3:
                    from .copper_song import _nb
                    tone=next(tone for tone in cols[times[0]] if _nb(tone)==w[a,y,q])
                    for tick in times: cols[tick][tone]+=1
                    sites.remove(event)
                    for h0 in (0,-1,-2): w.pop((a,h0,q),None)
                    for prev in modules:
                        if prev['z']==q-1: prev['sites']-=1
            for event in s.copy():
                a,y,q,times,tone=event
                if q==1 and w.get((a+shift,0,z+2))==STONE:
                    s.remove(event)
                    for h0 in (0,-1,-2): piece.pop((a,h0,q),None)
        elif folded:
            folded_link(w,u,z,first-time)
        elif shift:
            _put(w,(u,0,z-8),_rep('north',4))
            _put(w,(u,0,z-7),STONE)
            for i in range(u-1,1,-1): _put(w,(i,0,z-7),_rep('east',4))
            _put(w,(1,0,z-7),STONE)
            for q in range(z-6,z): _put(w,(1,0,q),_rep('north',4))
            _put(w,(1,0,z),'minecraft:cyan_concrete')
        if not folded and not feed: _put(w,(1+shift,0,z),_rep('west',4))
        for (x,y,q),block in piece.items(): _put(w,(x+shift,y,z+q),block)
        j=[(x+shift,t) for x,t in j]
        if not feed: next_start[z+(20 if late and z==6 else 12)]=(j[-1][0],j[-1][1]-3+gap)
        for x,y,q,times,tone in s:
            for t in times: cols[t][tone]-=1
            sites.append([x+shift,y+dy,z+q,times])
        for x,y,q,times in b: bulbs.append([x+shift,y+dy,z+q,times])
        modules.append(dict(y=dy,feedback=not feed,z=z,gap=gap,first=first,joins=j,blocks=len(piece),sites=len(s),kind=kind,
                            common_ticks=sorted({ts[0] for _,_,_,ts,_ in s if len(ts)==2})))

    if feed and bus:
        region_bus.share_period(w,bus,[v for v in modules if v['y']==dy])
        if early_bus:
            early_bus['tail']=bus
            bus=early_bus
    w=base
    for (a,y,q),block in lower.items(): _put(w,(a,y-4,q),block)
    if not modules and not holds: raise ValueError('no paired loops')
    rest=Counter({(t,i,k):v for t,row in cols.items() for (i,k),v in row.items() if v})
    main=[];top,_,stats=build_main(rest,width,lead,sites=main)
    for (x,y,z),block in top.items(): _put(w,(x,y+level,z),block)
    sites.extend([x,y+level,z,t] for x,y,z,t in main)
    x=width//2+4; h=min(max(y for _,y,_,_ in sites)//2-level,sum((u-3)%12 not in (0,11) for u in range(4,x-2)))
    h=max(h,0);launch={};_,entry=_central_launch(launch,x,h,splitter=False);del launch[2,0,0]
    for (a,y,z),block in launch.items(): _put(w,(a-2,y+level,z),block)
    _support(w);ear=(x-1,h+level+1.12,0)
    for lamp in bulbs: lamp[3]=[[entry+2*(lead+t),j==0] for j,t in enumerate(lamp[3])]
    bulbs.extend([a,y,q,[[entry+2*(lead+t),lit] for t,lit in edges]] for a,y,q,edges in clocks)
    w={(-a,b,c):s.replace('east','TMP').replace('west','east').replace('TMP','west') for (a,b,c),s in w.items()}
    for row in sites+bulbs: row[0]*=-1
    ear=(-ear[0],*ear[1:])
    for module in modules: module['joins']=[(-u,t) for u,t in module['joins']]
    return w,dict(bus=bus,source=str(path),lever=(2-x,h+level,0),length=max(stop,raw.header.song_length),notes=len(raw.notes),sites=sites,bulbs=bulbs,modules=modules,packed=stats,blocks=len(w),sound_lead_gt=entry+2*lead-1,tick_rate=2*raw.header.tempo,ear=ear,size=world_bounds(w)['size'],radius=max(dist(ear,p[:3]) for p in sites),holds=holds,warnings=warnings,circuit='joint' if holds and modules else 'sustain' if holds else 'paired LR')


def select_decks(path, widths=(40,42,44,46,48,50,52,54,56,58,60)):
    """Choose the cheapest full placement at equal topology coverage."""
    options=[]; best=None
    raw=pynbs.read(str(path))
    length=max((n.tick+1 for n in raw.notes),default=0)
    layouts=[(None,8)]

    widths=tuple(widths)
    mode='joint'
    for i in range(1):
        order=SHAPES[i:]+SHAPES[:i]
        for late,count,width in ((t,n,d) for t,n in layouts for d in widths):
            try:
                w,m=compile_decks(path,width,count,order=order,late=late,mode=mode)
            except ValueError as exc:
                if str(exc) in ('missing isolation delay','no paired loops','link delay'): continue
                raise
            kinds=[v['kind'] for v in m['modules']]
            late_shared=sum(len(v['common_ticks']) for v in m['modules'] if v['first']>=length//2)
            options.append(dict(mode=mode,sites=len(m['sites']),width=width,kinds=kinds,blocks=len(w),radius=m['radius'],late=late,late_shared=late_shared))
            if m['radius']>=46: continue
            key=(-len(set(kinds)&set(SHAPES)),prod(m['size'])//15000,len(m['sites']),prod(m['size']),len(w),m['radius'])
            if best is None or key<best[0]:
                m['search_mode']=mode
                best=key,w,m,width
    if best is None:
        from .native_lr import select_native
        return select_native(path)
    _,w,m,width=best
    m.update(width=width,alternatives=options)
    return w,m
