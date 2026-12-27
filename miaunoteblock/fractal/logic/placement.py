"""Search bank-level placement transforms while preserving local timing."""
from math import dist


def ear_radius(sites):
    ear=tuple((min(p[i] for p in sites)+max(p[i] for p in sites))/2 for i in range(3))
    return ear,max(dist(ear,p[:3]) for p in sites)


def bbox(world):
    lo=tuple(min(p[i] for p in world) for i in range(3));hi=tuple(max(p[i] for p in world) for i in range(3))
    return lo,hi


def translate(world,sites,delta):
    dx,dy,dz=delta
    return ({(x+dx,y+dy,z+dz):s for (x,y,z),s in world.items()},
            [(x+dx,y+dy,z+dz,t) for x,y,z,t in sites])


def overlap(a,b,pad=1):
    alo,ahi=bbox(a);blo,bhi=bbox(b)
    return all(not(ahi[i]+pad < blo[i] or bhi[i]+pad < alo[i]) for i in range(3))


def candidates(worlds,sites,step=4):
    """Try 2x2, X/Y and Z/Y rigid bank arrangements."""
    n=len(worlds)
    for ax,az in ((0,2),(0,1),(2,1)):
      for order in (list(range(n)),list(reversed(range(n)))):
        offsets=[None]*n;ca=cb=height=0
        for q,idx in enumerate(order):
            lo,hi=bbox(worlds[idx]);sz=[hi[i]-lo[i]+1 for i in range(3)]
            if q and q%2==0:ca=0;cb+=height+step;height=0
            d=[0,0,0];d[ax]=ca-lo[ax];d[az]=cb-lo[az]
            offsets[idx]=tuple(d);ca+=sz[ax]+step;height=max(height,sz[az])
        moved=[translate(w,p,o) for w,p,o in zip(worlds,sites,offsets)]
        merged={};pts=[];ok=True
        for w,p in moved:
            if merged.keys()&w.keys():ok=False;break
            merged.update(w);pts.extend(p)
        if ok:
            ear,r=ear_radius(pts);yield offsets,merged,pts,ear,r
