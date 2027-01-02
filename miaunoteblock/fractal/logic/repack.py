"""Reassign copies to wired replay ports, without extending any voice rail."""
from collections import Counter, defaultdict
from itertools import permutations
from math import dist


def promote(parts):
    """Fund a longer replay by dissolving shorter ones only at a net saving."""
    if not parts or list(parts[-1][1])!=[0]:
        return parts
    modules = [(b.copy(),s) for b,s in parts]
    rest = modules[-1][0]
    owners = defaultdict(list)
    for j,(body,calls) in enumerate(modules[:-1]):
        if len(calls)!=2:
            continue
        for t,i,k in body:
            for u in calls:
                owners[t+u,i,k].append((j,t))
    for body,calls in modules[:-1]:
        if len(calls)<4 or not owners:
            continue
        columns = Counter(t for t,i,k in body.elements())
        last = max(columns)
        capacity = 3*((max(columns.values())+2)//3)
        # Keep a previously unmatched copy as a seed to bound this search.
        seeds = {(t-u,i,k) for t,i,k in rest for u in calls if 0<=t-u<=last}
        for t,i,k in sorted(seeds):
            points = [(t+u,i,k) for u in calls]
            while columns[t]<capacity:
                missing = {p for p in points if not rest[p]}
                drops = []
                while missing and len(drops)<len(calls)-2:
                    edge = None
                    for p in sorted(missing):
                        for j,v in owners.get(p,()):
                            b,starts = modules[j]
                            if b[v,i,k]:
                                hits = {(v+u,i,k) for u in starts}
                                option = (-len(hits & missing),j,v,hits)
                                if edge is None or option[:3]<edge[:3]:
                                    edge = option
                    if not edge:
                        break
                    _,j,v,hits = edge
                    drops.append((j,v,hits))
                    missing -= hits
                if missing:
                    break
                for j,v,hits in drops:
                    modules[j][0][v,i,k] -= 1
                    rest.update(hits)
                rest.subtract(points)
                body[t,i,k] += 1
                columns[t] += 1
    return [(clean,s) for b,s in modules if (clean:=+b)]


def pair_exchanges(parts, reverse=False, *, origins=None):
    """Find augmenting paths between two unmatched copies of the same tone.

    Replace AB by XA and BY. The two added edges can use different physical
    inputs. A repeated note is counted once per copy and simultaneous chords
    must still fit in the existing fan on every affected rail.
    """
    if not parts or list(parts[-1][1]) != [0]:
        return parts
    modules = [(b.copy(),s) for b,s in parts]
    rest = modules[-1][0]
    pairs = [(j,s[1]) for j,(b,s) in enumerate(modules) if len(s)==2 and b]
    if not pairs:
        return parts
    used,cap,end = {},{},{}
    for j,_ in pairs:
        col = Counter(t for t,i,k in modules[j][0].elements())
        used[j] = col
        cap[j] = 3*((max(col.values())+2)//3)
        end[j] = max(col)

    def options(t,i,k):
        for j,gap in pairs:
            for u in (t-gap,t+gap):
                a = min(t,u)
                if (origins[j] if origins else 0)<=a<=end[j] and rest[u,i,k] and used[j][a]<cap[j]:
                    yield j,a,u

    for j,gap in pairs:
        body = modules[j][0]
        for t,i,k in sorted(body,reverse=reverse):
            for _ in range(body[t,i,k]):
                used[j][t] -= 1
                best = None
                for a,x,u in options(t,i,k):
                    used[a][x] += 1
                    rest[u,i,k] -= 1
                    for b,y,v in options(t+gap,i,k):
                        cost = (int(used[a][x]%3==1)+int(used[b][y]%3==0),
                                -max(u,v),a,x,u,b,y,v)
                        if best is None or cost<best:
                            best = cost
                    rest[u,i,k] += 1
                    used[a][x] -= 1
                if best is None:
                    used[j][t] += 1
                    break
                _,_,a,x,u,b,y,v = best
                body[t,i,k] -= 1
                for dest,tick,other in ((a,x,u),(b,y,v)):
                    used[dest][tick] += 1
                    modules[dest][0][tick,i,k] += 1
                    rest[other,i,k] -= 1
    # A swap can free a previously saturated port at a different attack.
    for t,i,k in sorted(rest,reverse=reverse):
        while rest[t,i,k]:
            edge = min(options(t,i,k),key=lambda e:used[e[0]][e[1]]%3==0,default=None)
            if edge is None:
                break
            j,a,u = edge
            used[j][a] += 1
            modules[j][0][a,i,k] += 1
            rest[t,i,k] -= 1
            rest[u,i,k] -= 1
    return [(clean,s) for b,s in modules if (clean:=+b)]


def envelope(world):
    """Conservative Z extents for the timer, transition and music layers."""
    bottom = [z for x,y,z in world if y<=1]
    top = [z for x,y,z in world if y>=1]
    return ((min(bottom),max(bottom)),(min(top),max(top)),
            min(y for x,y,z in world),max(y for x,y,z in world))


def pitch(a,b):
    # Include the glass ramp in both slices. Keep a blank Z plane between
    # independent conductors, rounding up to the next solid bus tap.
    d = max(a[i][1]-b[i][0]+2 for i in (0,1))
    return d+d%2


def separated(worlds,offsets):
    boxes = [envelope(w) for w in worlds]
    for i,(_,y,z) in enumerate(offsets):
        for j,(_,h,q) in enumerate(offsets[:i]):
            a,b = boxes[i],boxes[j]
            if y==h:
                if q-z<pitch(a,b) and z-q<pitch(b,a):
                    return False
            elif y+a[2]<=h+b[3]+1 and h+b[2]<=y+a[3]+1:
                return False
    return True


def outlines(previews,specs):
    """Rank independent deck orders using the actual timer and music extents."""
    from .multi_lr import _upper_delay
    boxes = [envelope(w) for w,_ in previews]
    # Keep the eight extremal note sites per bank for cheap ranking only.
    # The placed result is checked against every note and every block.
    corners = []
    for _,points in previews:
        corners.append({tuple(max(points,key=lambda p:a*p[0]+b*p[1]+c*p[2])[:3])
                        for a in (-1,1) for b in (-1,1) for c in (-1,1)})
    def deck(order):
        row = {}
        for i in order:
            at = max((z+pitch(boxes[j],boxes[i]) for j,z in row.items()),default=0)
            row[i] = at
        return row

    n = len(boxes)
    ranked = {}
    for order in permutations(range(n)):
        for split in range(1,n+1):
            low,high = deck(order[:split]),deck(order[split:])
            h = 0
            if high:
                gap = max(boxes[i][3] for i in low)-min(boxes[i][2] for i in high)+2
                h = max(4,4*((gap+3)//4))
                if h>72:
                    continue
            def bounds(row):
                return (min(z+min(boxes[i][0][0],boxes[i][1][0]) for i,z in row.items()),
                        max(z+max(boxes[i][0][1],boxes[i][1][1]) for i,z in row.items()))
            shift = 0
            if high:
                shift = 2*round((sum(bounds(low))-sum(bounds(high)))/4)
            for delta in {0,shift}:
                offsets = tuple((0,0,low[i]+max(0,-delta)) if i in low
                                else (0,h,high[i]+max(0,delta)) for i in range(n))
                if offsets in ranked:
                    continue
                pts = [(x,y+dy,z+dz) for corner,(_,dy,dz) in zip(corners,offsets)
                       for x,y,z in corner]
                mid = tuple((min(a)+max(a))/2 for a in zip(*pts))
                r = max(dist(p,mid) for p in pts)
                lo,hi = bounds({i:o[2] for i,o in enumerate(offsets)})
                height = max(boxes[i][3]+o[1] for i,o in enumerate(offsets))+2
                area = (hi-lo+1)*height
                arrivals = [s['arrival_local']+z//2+_upper_delay(y)
                            for s,(_,y,z) in zip(specs,offsets)]
                lead = max(a+max(0,s['required']) for a,s in zip(arrivals,specs))
                cost = sum(lead-a for a in arrivals)+max(low.values())+max(high.values(),default=0)+2*h
                ranked[offsets] = (r,area,cost)
    out = {}
    for key in (lambda v:(v[0],v[1]),lambda v:(v[0]>=48,v[1],v[2]),
                lambda v:(v[0]>=48,v[2],v[1])):
        for offsets in sorted(ranked,key=lambda o:key(ranked[o]))[:4]:
            out[offsets] = dict(kind='profile_stack' if any(y for _,y,z in offsets)
                                else 'profile_serial',offsets=offsets)
    return list(out.values())


def refine(score,parts,incumbent,errors):
    """Apply the same cost ceiling to all allocations and deck orders."""
    from .multi_lr import _route,place
    from .branch_bank import coalesce
    from .content_lr import classify
    old,_,meta = incumbent
    notes,blocks,repeaters,radius,volume,_,width = old
    before = dict(boxes=notes,blocks=blocks,repeaters=repeaters,radius=radius,volume=volume)
    best = incumbent
    winning_parts = parts
    selected = (notes,blocks*volume,blocks,repeaters,radius)
    promoted = promote(parts)
    options = []
    for candidate in (pair_exchanges(promoted),pair_exchanges(promoted,True),parts):
        if candidate not in options:
            options.append(candidate)
    for group in options:
        count = sum(b.total() for b,_ in group)
        if count>selected[0]:
            continue
        banks = list(coalesce(group))
        if not 2<=len(banks)<=5:
            continue
        for span in (width,width-2,width+2,width-4):
            try:
                layouts = _route(score,banks,span,0,preview_only=True)
            except ValueError as exc:
                errors.append(f'profile {span}: {exc}')
                continue
            for layout in layouts:
                try:
                    w,m = place(score,banks,span,0,layout=layout)
                except ValueError as exc:
                    errors.append(f'profile {span}: {exc}')
                    continue
                size = len(w)
                if (m['radius']>radius or m['volume']-size>volume-blocks or
                        size-count>blocks-notes or size>blocks or m['volume']>volume):
                    continue
                reps = sum('repeater[' in s for s in w.values())
                rank = (count,size*m['volume'],size,reps,m['radius'])
                if reps>repeaters or rank>=selected:
                    continue
                if count!=len(m['sites']) or count!=sum('note_block[' in s for s in w.values()):
                    raise ValueError('repacked site count differs from physical notes')
                details = dict(meta['content'],**classify(score,group))
                m.update(width=span,clearance_pad=0,row_limits=meta['row_limits'],pack_delays=True,
                         previous_cost=meta['previous_cost'],content=details,
                         scheduler_kind=meta['scheduler_kind'],before_repack=before,
                         exchanged_boxes=notes-count)
                selected = rank
                winning_parts = group
                best = (count,size,reps,m['radius'],m['volume'],0,span),w,m
    from .joint_lr import refine_joint
    return refine_joint(score,winning_parts,best,errors)
