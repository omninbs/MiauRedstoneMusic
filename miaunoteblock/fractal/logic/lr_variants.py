"""Extend existing LR ports rather than scheduling every matching note."""
from collections import Counter
from dataclasses import replace
from math import dist
from .frequent import roll
from .fork_cell import cell
from .program import _line
from .physical import _support, _put


def extend(bank, pool, margin, capacity):
    # Join nearby variants across small edits. Never grow from an isolated hit.
    anchors=sorted(set(t for t,i,k in bank.notes))
    body=bank.notes.copy()
    counts=Counter(t for t,i,k in body.elements())
    for t,i,k in sorted(pool):
        u=t-bank.start
        if not 0<=u<=anchors[-1]+margin or min(abs(u-a) for a in anchors)>margin:
            continue
        second=(t+bank.gap,i,k)
        n=min(pool[t,i,k],pool[second],capacity-counts[u])
        if n>0:
            body[u,i,k]+=n
            counts[u]+=n
            pool[t,i,k]-=n
            pool[second]-=n
    return replace(bank,notes=body)


def variants(mined, middle, margin):
    parts=list(mined)
    pool=parts[2]-middle.expanded()
    parts[5]=extend(parts[5],pool,15,2)
    middle=extend(middle,pool,margin,6)
    parts[6]=extend(parts[6],pool,margin,9)
    first=parts[5]
    end=max(first.notes)[0]+first.start
    rows=roll(+pool)
    forks=[]
    last=end
    for t in sorted(rows):
        if t<last+12 or t>=first.start+first.gap or t-last>24: continue
        a,b=rows[t],rows[t+first.gap]
        if a-b and b-a:
            left,right=min(a-b),min(b-a)
            pool[t,*left]-=1
            pool[t+first.gap,*right]-=1
            forks.append((t,left,right))
            last=t
            if len(forks)==2: break
    parts[2]=+pool+middle.expanded()
    return tuple(parts),middle,forks


def attach(world,m,first,forks):
    if not forks: return
    gap=first.gap
    end=max(first.notes)[0]+first.start
    tips=[p for p in m['sites'] if p[3]==[end,end+gap]]
    if len(tips)!=1 or gap<32: raise ValueError('ambiguous replay terminal')
    x,y,z,_=tips[0]
    if 'facing=east' not in world.get((x+1,y,z),''): raise ValueError('not an outward leg')
    arm={}; u=1; last=end
    for t,a,b in forks:
        u=_line(arm,u,0,t-7-last)
        piece,info=cell(a,b)
        from .tree_select import _mirror
        for (i,j,k),state in piece.items(): _put(arm,(u+i,j,-k),_mirror(state))
        for name,tick in [('a_pos',t),('b_pos',t+gap)]:
            i,j,k=info[name]
            m['sites'].append([x-u-i,y+j,z-k,[tick]])
        m['bulbs'].append([x-u-1,y,z,[[m['sound_lead_gt']+1+2*(tick-7),lit]
                                      for tick,lit in ((t,True),(t+gap,False))]])
        u+=5; last=t+3
    _support(arm)
    for (i,j,k),state in arm.items():
        p=x-i,y+j,z+k
        if p in world: raise ValueError('occupied branch cavity')
        world[p]=state.replace('east','TMP').replace('west','east').replace('TMP','west')
    from ..render import world_bounds
    bounds=world_bounds(world)
    m.update(size=bounds['size'],volume=bounds['volume'],blocks=len(world),
             radius=max(dist(m['ear'],p[:3]) for p in m['sites']))
    m['banks'].append(dict(starts=[first.start,first.start+gap],stats=dict(
        layout='LR alternating',notes=2*len(forks),blocks=len(arm),size=world_bounds(arm)['size'])))
