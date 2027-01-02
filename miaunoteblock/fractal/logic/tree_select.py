"""Stacked LR controller. One clock per replay edge, not per voice.

The controller is below both music decks. Coordinates are reflected in Z for
sibling 2. Times are redstone ticks from the observer's rising edge, except
bulb edges (absolute game ticks relative to the lever, as in paper_lr6).
"""
from collections import Counter, defaultdict
from math import dist

from . import lr_clock
from .physical import STONE, _put, _rep, _support, _bulb, _comp, _note
from .program import _line
from .reference_main import build_main
from ..render import world_bounds


X = -10
LEAD = 24


def _mirror(state):
    return state.replace('north','TEMP').replace('south','north').replace('TEMP','south')


def _ramp(w, z, height, dx=0):
    """Two independent glass climbs separated by an isolating diode."""
    # At height 26 both legs have 13 rises, i.e. 14 dust per diode.
    if height % 2 or not 4 <= height <= 26:
        raise ValueError('riser budget')
    # An odd climb exits on the opposite side. The output diode would
    # otherwise occupy the column of the penultimate dust and lack support.
    mid = height//2 | 1
    for x,low,high in ((-6+dx,0,mid),(-3+dx,mid,height)):
        _put(w,(x-1,low,z),_rep('west'))
        for h in range(low,high+1):
            u = x + (h-low)%2
            _put(w,(u,h-1,z),'minecraft:glass')
            east = 'up' if u==x else 'side'
            west = 'up' if u!=x and h<high else 'side'
            _put(w,(u,h,z),f'minecraft:redstone_wire[east={east},west={west},north=none,south=none,power=0]')
    _put(w,(dx-1,height,z),_rep('west'))


def _line_budget(w, path, ticks):
    spare = ticks-len(path)
    if not 0 <= spare <= len(path)*3:
        raise ValueError('delay budget')
    for x,q,d in path:
        extra = min(3,spare)
        spare -= extra
        _put(w,(x,0,q),_rep(d,1+extra))


def _fold(w, q, end, ticks, pairs, sign):
    """Alternating two-row folds from X,q to X,end, isolated at X-2.

    Endpoints are conductors owned by the caller. The path may run alongside
    a faster copy at X; only its first and last diodes touch that trunk.
    """
    if pairs<1 or end-q < 4*pairs-2:
        raise ValueError('fold clearance')
    out,back = ('east','west') if sign<0 else ('west','east')
    inner = X+2*sign
    fixed = 2 + (end-q) - (2*pairs-1)
    width = max(1, ((ticks+3)//4-fixed+2*pairs-1)//(2*pairs))
    far = inner+sign*(width+1)
    path=[(X+sign,q,out)]
    for j in range(2*pairs):
        row=q+2*j if j<2*pairs-1 else end
        start,finish,d,step = (inner,far,out,sign) if j%2==0 else (far,inner,back,-sign)
        for x in (start,finish): _put(w,(x,0,row),STONE)
        path.extend((x,row,d) for x in range(start+step,finish,step))
        if j<2*pairs-1:
            next_row = row+2 if j<2*pairs-2 else end
            path.extend((finish,r,'north') for r in range(row+1,next_row))
    path.append((X+sign,end,back))
    _line_budget(w,path,ticks)


def _divider(w, ticks, tap, lamps, shift=0):
    """Adapt the all-dark counter to a through port at z=10 -> z=18.

    Bypass its 13rt approach. The old output cost first-5 rt, so including
    the one-diode return it now costs first-17. Each lateral shift extends
    the approach AND return by one diode; only the approach shifts bit edges.
    """
    if shift<0 or not 400<=ticks+17-2*shift<=4760:
        raise ValueError('clock budget')
    local={}
    meta=lr_clock.trunk(local,ticks+17-2*shift,compact_output=True)
    if not meta.get('clock_count'): raise ValueError('clock budget')
    # A mirrored observer sees the later placement of its input comparator
    # as an edge. Feed both gates from the existing master pulse instead:
    # 3 diodes replace the 2rt detector; remove 1rt from BOTH sampling arms.
    # The counter, sampling time and feedback period are unchanged.
    for z in (27,28,29): local[2,0,z]=_rep('north')
    local[3,0,30]=_rep('west',2)
    local[3,0,32]=_rep('west')
    for (x,y,z),s in local.items():
        if x==-2 or (x,z)==(-1,0): continue
        _put(w,(X+2+x+shift,y,34-z),_mirror(s))
    for x in range(1,shift+1): _put(w,(X+x,0,10),_rep('west'))
    for x in range(1,shift+2): _put(w,(X+x,0,18),_rep('east'))
    for x,y,z,edges in meta['bulb_edges']:
        if (x,z)==(2,27): continue  # removed detector, not a counter bit
        lamps.append([X+2+x+shift,y,34-z,[[2+2*(tap+shift+t-9),lit] for t,lit in edges]])
    coarse=(meta['clock_count']-1)*meta['clock_period']
    fixed=39+2*shift
    assert fixed+coarse+meta['fine_rt']==ticks
    return dict(period=meta['clock_period'],cycles=meta['clock_count'],delay=ticks,
                fixed_rt=fixed,coarse_rt=coarse,fine_rt=meta['fine_rt'])


def _controller(child, side, early, clocks=True):
    """Render a one-shot prefix, followed by two disjoint activation paths."""
    a,b=child.starts
    gap=b-a
    w={}; lamps=[]; clock=None; shift=0
    def block(z): _put(w,(X,0,z),STONE)
    def straight(z,t,delay):
        _line_budget(w,[(X,i,'north') for i in range(z+1,t)],delay)
    # The first edge needs only a small local lead in the music bank.
    # Share longer waits before the fork. The long gap and prefix clocks
    # use the same pocket, so choose the larger of the two delays.
    first=max(1, a-early)
    if clocks and first>=400 and first>gap:
        split=20
        block(10); straight(0,10,9)
        block(18); block(split); straight(18,split,1)
        clock=_divider(w,first-10,9,lamps)
        clock['role']='prefix'
        prefix=first
    else:
        use_divider=clocks and gap>=400
        split=10 if use_divider else (8 if first>12 else 4)
        block(split)
        prefix=max(split-1,first)
        if prefix<=4*(split-1):
            straight(0,split,prefix)
        elif use_divider and prefix<=950 and gap>=600:
            # Use two passes under the songs before the replay counter. Its
            # footprint moves east just far enough to clear the folded runs.
            block(2); straight(0,2,1)
            block(8); straight(8,split,1)
            _fold(w,2,8,prefix-2,2,1)
            shift=max(x for x,y,z in w)-X+1
        elif use_divider:
            block(2);straight(0,2,1)
            _fold(w,2,split,prefix-1,2,-1)
        else:
            # Put the prefix underneath the music, not beyond the west wall.
            # One diode between the folds prevents the delayed copy from
            # backfeeding the earlier merge.
            block(split-2);straight(split-2,split,1)
            block(2);straight(0,2,1)
            _fold(w,2,split-2,prefix-2,1,1)
    if clocks and gap>=400 and clock is None:
        end=18; block(end); straight(split,end,7)
        clock=_divider(w,gap+7,prefix,lamps,shift)
        clock['role']='replay'
    else:
        pairs=max(1,(gap+383)//384)
        end=split+4*pairs-2
        block(end); straight(split,end,end-split-1)
        _fold(w,split,end,gap+end-split-1,pairs,1)
    # A clock's final diode drives X from the east; take the music feed
    # from a second conductor so the glass riser does not face that diode.
    block(end+2); straight(end,end+2,1)
    rise=prefix+end-split
    if side<0:
        w={(x,y,-z):_mirror(s) for (x,y,z),s in w.items()}
        for lamp in lamps: lamp[2]*=-1
    return w,lamps,dict(z=side*(end+2),rise=rise,prefix=prefix,gap=gap,clock=clock)


def _branch(child, delay, width):
    """Only a first-pass difference can use the rising edge of a dark bulb.
    Every rejected event remains in the parent, including duplicate voices.
    """
    a,b=child.starts
    rows=defaultdict(list)
    for branch in child.branches:
        for t,i,k in branch['events'].elements():
            if a<=t<a+child.span: rows[t].append((i,k))
    rail={}; points=[]; taken=Counter()
    x=3; last=a+1-delay
    for t,row in sorted(rows.items()):
        if t<last or (points and t-last>8): break
        if x+(t-last+3)//4>width: break
        x=_line(rail,x,0,t-last)
        for q,(i,k) in zip((0,1,-1),sorted(row)):
            _note(rail,(x,0,q),(i,k))
            points.append([x,0,q,[t]])
            taken[t,i,k]+=1
        x+=1; last=t
    if taken:
        _put(rail,(1,0,0),_bulb(False)); _put(rail,(2,0,0),_comp('west'))
    return rail,points,taken


def compile_forest(root,width=52,layout='conveyor',*,early=0, inset=12):
    """Two disjoint regional ports, each driving one polyphonic music bank."""
    if not 1<=len(root.children)<=2:
        raise ValueError('expected one or two regional taps')
    w={(X,0,0):STONE,(X-1,0,0):'minecraft:observer[facing=west,powered=false]',
       (X-2,0,0):'minecraft:lever[face=wall,facing=west,powered=false]'}
    sites=[]; lamps=[]; ports=[]
    events=root.local.copy()
    def put(x,z,state): _put(w,(x,0,z),state)
    def ramp(z,h):
        put(X+1,z,_rep('west'));put(X+2,z,STONE)
        _ramp(w,z,h)
    def music(body,z,h,delay,starts,mode):
        points=[]
        blocks,_,stats=build_main(body,width,delay,sites=points,layout=mode)
        for (x,y,q),s in blocks.items(): _put(w,(x,y+h,z+q),s)
        for x,y,q,ts in points: sites.append([x,y+h,z+q,[t+ts[0] for t in starts]])
        return stats
    for child,sign in zip(root.children,(1,-1)):
        local,edges,port=_controller(child,sign,early)
        for p,s in local.items(): _put(w,p,s)
        lamps.extend(edges)
        z=port['z']; tick=port['rise']; a,b=child.starts
        # Distribute A-only events from a third isolated tap, outside both
        # controller folds. The second arrival resets this bulb without sound.
        for br in child.branches: events.update(br['events'])
        rail,points,used=_branch(child,LEAD+a-tick-1,width+5)
        if used:
            q=z+2*sign
            put(X,z+sign,_rep('north' if sign>0 else 'south'));put(X,q,STONE)
            for (x,y,r),s in rail.items(): _put(w,(x+X,y,q+r),s)
            sites.extend([x+X,y,q+r,ts] for x,y,r,ts in points)
            lamps.append([X+1,0,q,[[2+2*(tick+1+offset),lit] for offset,lit in ((0,True),(b-a,False))]])
            events.subtract(used)
        # Move the bank inward above the timer instead of extending its
        # outer wall. The two-column landing at x=-2 buys 2 blocks per rt.
        if inset<2 or inset%2: raise ValueError('inset must be positive and even')
        center=sign*min(abs(z),inset)
        travel=abs(z-center)//2
        if travel:
            _ramp(w,z,6,dx=-2)
            for q in range(z,center,-2*sign):
                _put(w,(-2,6,q),STONE)
                _put(w,(-2,6,q-sign),_rep('south' if sign>0 else 'north'))
            _put(w,(-2,6,center),STONE)
            _put(w,(-1,6,center),_rep('west'))
        else:
            ramp(z,6)
        if child.children: raise ValueError('unassigned descendant')
        stats=music(child.local,center,6,LEAD+a-tick-4-travel,child.starts,'conveyor')
        port.update(starts=child.starts,span=child.span,selected=used.total(),rows=stats['rows'],bank_z=center)
        ports.append(port)
    height=max(y for x,y,z in w)+4
    height+=height%2
    ramp(0,height)
    music(+events,0,height,LEAD-4,[0],layout)
    _support(w)
    ear=tuple((max(p[i] for p in sites)+min(p[i] for p in sites))/2 for i in range(3))
    return w,dict(tree=root.describe(),ports=ports,layout=layout,width=width,ear=ear,
                  radius=max(dist(ear,p[:3]) for p in sites),size=world_bounds(w)['size'],
                  blocks=len(w),sites=sites,bulbs=lamps,length=root.span,notes=root.expand().total(),
                  lever=(X-2,0,0),sound_lead_gt=1+2*LEAD)
