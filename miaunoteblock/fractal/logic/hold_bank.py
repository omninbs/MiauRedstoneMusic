"""Finite 2-gt retrigger oscillators tapped from a shared time line."""
from .physical import STONE,_put,_note,_rep,_bulb,_comp
from .loop import _dust
from .program import _line
from .sustain import find_sustains


def oscillator(w,x,z,tone,length,period=1):
    def put(a,b,s): _put(w,(x+a,0,z+b),s)
    put(0,1,_bulb(False));put(0,2,_comp('north'))
    put(0,3,'minecraft:observer[facing=north,powered=false]');put(0,4,STONE)
    # New LR odd/even cells: the observer drives the wool conductor (strong),
    # not a dust endpoint. Bend the input away from the adjacent return note.
    put(-1,5,_dust(east='side',west='side'))
    put(0,5,_dust(west='side',south='side'))
    delay=max(1,period//2)
    put(0,6,_rep('north',delay));put(1,6,_rep('south',delay))
    put(1,7,_dust(north='side',south='side'))
    _note(w,(x,0,z+7),tone)
    if period==1:
        _note(w,(x+1,0,z+5),tone)
    else:
        put(1,5,STONE)
    # Lock the return diode in its low phase before the last strike feeds back.
    lock=(length-1)*period+delay+1
    span=(lock+7)//8+1
    put(span,4,STONE);put(span,6,STONE)
    path=[(a,4,'west') for a in range(1,span)]+[(span,5,'north')]+[(a,6,'east') for a in range(span-1,1,-1)]
    spare=lock-len(path)
    for a,b,side in path:
        d=min(3,spare);spare-=d;put(a,b,_rep(side,d+1))
    assert not spare
    return span


def periodic(cols):
    from collections import defaultdict
    times=defaultdict(set)
    for t,row in cols.items():
        for tone,n in row.items():
            if n>0: times[tone].add(t)
    for tone,ts in times.items():
        for step in (2,4,6,8):
            for start in sorted(ts):
                if start-step in ts: continue
                n=1
                while start+n*step in ts: n+=1
                if n>=6: yield start,tone,step,min(n,1+120//step)


def joint_bank(raw,cols,w,sites,bulbs,lead):
    rows={z:[0,abs(z)//2+(9 if z>0 else 4)-lead,0] for z in (-8,2,-18,12)}
    result=[]
    def place(start,tone,p,n):
        t=start-2-max(1,p//2)
        ticks=list(range(start,start+n*p,p))
        if not all(cols[u][tone]>0 for u in ticks): return
        for z,(x,last,edge) in rows.items():
            delay=t-last
            a=x+1+(delay+3)//4
            if delay<=0 or a<=edge+1 or a>49: continue
            if not x:
                sign=1 if z>0 else -1
                for q in range(2 if sign>0 else -6,z+sign,2*sign):
                    if (0,0,q) not in w:
                        _put(w,(0,0,q-sign),_rep('north' if z>0 else 'south'));_put(w,(0,0,q),STONE)
            x=_line(w,x+1,z,delay);_put(w,(x,0,z),STONE)
            rows[z]=x,t,x+oscillator(w,x,z,tone,n,p)
            bulbs.append([x,4,z+1,[t]])
            sites.append([x,4,z+7,ticks[::2] if p==1 else ticks])
            if p==1: sites.append([x+1,4,z+5,ticks[1::2]])
            for u in ticks: cols[u][tone]-=1
            result.append(dict(start=start,length=n,period=p,tone=tone,x=-x,y=4,z=z))
            return
    # Schedule shorter motifs only on existing taps or alongside longer runs.
    # Split >63-tick sustains, including overlapping identical voices.
    runs=[]
    for r in find_sustains(raw,12):
        start,left=r.start,r.length
        while left>=12:
            n=min(63,left-(left%2==0))
            runs.append((start,r.tone,n))
            start+=n;left-=n
    def take(start,tone,n):
        for _ in range(cols[start][tone]):
            size=len(result)
            place(start,tone,1,n)
            if len(result)==size: break
    for start,tone,n in sorted(runs,key=lambda r:(r[0],-r[2])):
        if start<200: take(start,tone,n)
    # Fit one shared late feeder. Count only mutually placeable taps, not
    # simultaneous voices. Prefer earlier windows over long idle delays.
    late=[r for r in runs if 186<=r[0]<=1800 and cols[r[0]][r[1]]>0]
    late.sort(key=lambda r:(r[0],-r[2]))
    if late:
        def score(first):
            x=10;last=first;edge=0;gain=0
            for start,tone,n in late:
                if start<first: continue
                a=x+1+(start-last+3)//4
                if a>49: break
                if a<=edge+1: continue
                gain+=n-2
                x,last,edge=a,start,a+(n+8)//8+1
            return gain-first/16,-first
        first=max({r[0] for r in late},key=score)
        pairs=max(1,(first-32+359)//360)
        # Avoid reserving empty negative lanes for a late-only song.
        target=min((z-10 for z,(x,_,_) in rows.items() if z<0 and x),default=-8)
        if target in rows and any(t<185 for t,_,_,_ in periodic(cols)):
            target=-28
        for z in list(rows):
            if z<=target: del rows[z]
        origin=target-4*pairs
        for q in range(-6,origin-1,-2):
            if (0,0,q) not in w:
                _put(w,(0,0,q+1),_rep('south'));_put(w,(0,0,q),STONE)
        # Leave horizontal travel to keep the notes near the listener.
        available=first-3-(abs(origin)//2+5-lead)
        span=(available-24)//(8*pairs)-1
        _put(w,(1,0,origin),_rep('west'));_put(w,(2,0,origin),STONE)
        for j in range(2*pairs):
            z=origin+2*j
            right=j%2==0
            for a in range(3,span+3):
                _put(w,(a,0,z),_rep('west' if right else 'east',4))
            end=span+3 if right else 2
            _put(w,(end,0,z),STONE);_put(w,(end,0,z+2),STONE)
            _put(w,(end,0,z+1),_rep('north',4))
        rows[target]=2,abs(origin)//2+5-lead+8*pairs*(span+1),2
        for start,tone,n in late:
            if start>=first: take(start,tone,n)
    for args in sorted(periodic(cols),key=lambda a:(-a[3],a[0])): place(*args)
    return result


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
