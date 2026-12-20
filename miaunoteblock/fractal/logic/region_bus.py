"""One long folded prefix, then short independently timed residual taps."""
from .physical import _put,_rep,STONE
from .inline_lr import fit,delayed,regions
from heapq import nlargest


def next_patch(cols,stop,previous):
    # Re-run on the residual; allow the first actual note well after the tap.
    peaks={gap for _,_,gap in nlargest(24,(r for r in regions(cols,stop)
           if previous+3<r[1]<previous+100))}
    best=None
    for d in (3,6,9,12):
        start=previous+d
        trial=fit(cols,start,stop,sorted(peaks)) if peaks else None
        if trial and (best is None or trial[0]>best[1][0]): best=start,trial
    if best is None:
        trial=fit(cols,previous+3,stop)
        if trial: best=previous+3,trial
    return best


def cluster(cols,stop,anchor):
    """Group correlation peaks by period before placing either member."""
    from collections import defaultdict
    peaks=defaultdict(int)
    for score,t,gap in regions(cols,stop):
        if anchor+6<=t<=anchor+120:
            peaks[gap]=max(peaks[gap],score)
    best=None
    for gap in nlargest(10,sorted(peaks),key=peaks.get):
        for offset in (6,12,18,24):
            start=anchor+offset
            a=fit(cols,start,stop,[gap])
            if not a: continue
            from collections import Counter
            residual=defaultdict(Counter,cols)
            # Copy only affected columns; never consume a rejected candidate.
            for _,_,_,ticks,tone in a[2]:
                for tick in ticks:
                    if residual[tick] is cols[tick]: residual[tick]=cols[tick].copy()
                    residual[tick][tone]-=1
            for d in (3,6,9,12):
                b=fit(residual,start+d,stop,[gap])
                if not b: continue
                saved=a[0][1]+b[0][1]
                cost=len(a[1])+len(b[1])+gap//2
                rank=12*saved+3*(len(a[3])+len(b[3]))-cost
                if best is None or rank>best[0]:
                    best=rank,{2:(start,a),8:(start+d,b)}
    return best[1] if best else None


def retime(w,bus,first):
    # Remove z=8's dedicated feed. The z=2 tap now drives it via the merger.
    assert bus['taps'][-1]['z']==8
    bus['taps'].pop()
    for q in range(8,14): del w[0,0,q]


def share_period(w,bus,modules):
    """Drive z=8 from the two rises at z=2, with no return edge."""
    taps={m['z']:m for m in modules}
    if not bus or not {2,8}<=taps.keys(): return
    src,dst=taps[2],taps[8]
    if src['gap']!=dst['gap']: return
    # Preserve melody coordinates. Instead of swapping rows, drive the z=8
    # merger from z=2 only when the logical ordering is reversed by the planner.
    diff=dst['first']-src['first']
    if not 3<=diff<=12: return
    span=(src['gap']+7)//8+3
    for x,y,z in list(w):
        if y==0 and ((4<=z<=6 and 2<=x<=span) or (x in (1,2,3) and z==8) or (x==2 and z==7) or (x==4 and z==7)):
            del w[x,y,z]
    for z in (3,5,7):
        d=min(4,diff-(7-z)//2);diff-=d
        _put(w,(4,0,z),_rep('north',d))
        if z<7: _put(w,(4,0,z+1),STONE)
    bus['shared_period']=dict(gap=src['gap'],source_z=2,destination_z=8)


def tail_match(cols,stop,length):
    """Rank physically fitted pairs, counting actual shared events per quarter."""
    half=(length+1)//2
    tail=(3*length+3)//4
    peaks=(r for r in regions(cols,stop) if r[1]>=max(60,half-80) and r[1]+r[2]+104>=tail)
    best=None
    for _,start,gap in nlargest(96,peaks,key=lambda r:r[0]+6*(r[1]>=half)+8*(r[1]+r[2]>=tail)-r[2]/100):
        trial=fit(cols,start,stop,[gap])
        if not trial: continue
        ticks=[t for *_,ts,tone in trial[2] if len(ts)==2 for t in ts]
        last=sum(t>=tail for t in ticks)
        if not last: continue
        rank=(sum(t>=half for t in ticks)+min(40,last)+len(ticks)/3-(start+gap)/120, last)
        if best is None or rank>best[0]: best=rank,start,trial
    return best or delayed(cols,stop)


def trunk(w,first):
    runs=2*max(1,(first+409)//410)
    origin=16+2*runs
    delay=first-8-origin//2
    span=(delay+4*runs-1)//(4*runs)
    _put(w,(-1,0,0),_rep('east'));_put(w,(-2,0,0),STONE)
    for z in range(2,origin+1,2):
        _put(w,(-2,0,z-1),_rep('north'));_put(w,(-2,0,z),STONE)
    _put(w,(-1,0,origin),_rep('west'));_put(w,(0,0,origin),STONE)
    cells=[(1,origin,'west'),(2,origin,'west')]
    for j in range(runs):
        z=origin-2*j
        for x in range(3,3+span): cells.append((x,z,'east' if j%2 else 'west'))
        end=2 if j%2 else span+3
        _put(w,(end,0,z),STONE);_put(w,(end,0,z-2),STONE)
        cells.append((end,z-1,'south'))
    spare=delay-len(cells)
    assert 0<=spare<=3*len(cells)
    for x,z,side in cells:
        d=min(3,spare);spare-=d
        _put(w,(x,0,z),_rep(side,1+d))
    _put(w,(1,0,16),_rep('east'));_put(w,(0,0,16),STONE)
    return dict(root=[-2,0,16],root_tick=first-10,delay=delay,fold_repeaters=len(cells),taps=[])


def tap(w,bus,z,first):
    prev=bus['taps'][-1] if bus['taps'] else dict(z=16,first=bus['root_tick']+9)
    spare=first-prev['first']-(prev['z']-z)//2
    for q in range(prev['z']-2,z-1,-2):
        d=min(3,spare);spare-=d
        _put(w,(0,0,q+1),_rep('south',1+d));_put(w,(0,0,q),STONE)
    assert not spare
    bus['taps'].append(dict(z=z,first=first))
