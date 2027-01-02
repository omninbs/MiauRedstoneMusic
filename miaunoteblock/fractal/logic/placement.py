"""Search bank-level placement transforms while preserving local timing."""
from math import dist


def ear_radius(sites):
    ear=tuple((min(p[i] for p in sites)+max(p[i] for p in sites))/2 for i in range(3))
    return ear,max(dist(ear,p[:3]) for p in sites)


def listening_position(world, sites, center, radius):
    """Find an unobstructed two-block listening column, in block-center coordinates.

    An asymmetric bank can have an empty corner far above the optimal listener.
    Refine the bounding-box midpoint by moving toward the farthest real note.
    This is a heuristic. Always measure the chosen position against every site.
    """
    points = [tuple(p[:3]) for p in sites]
    anchors = [center]
    if 45 <= radius < 56:
        c = center
        best = radius
        for step in range(6, 106):
            far = max(points, key=lambda p: dist(c, p))
            r = dist(c, far)
            if r < best:
                best = r
                anchors = [c, center]
            c = tuple(a+(b-a)/step for a,b in zip(c,far))
    candidate = None
    # Standing eye height is 1.62 above the feet. An empty column can also
    # be reached in flight. Do not add a platform that might couple redstone.
    for anchor in anchors:
        x,y,z = (round(a) for a in anchor)
        for dx in (0,-1,1):
            for dy in (0,-1,1):
                for dz in (0,-1,1):
                    head = (x+dx,y+dy,z+dz)
                    if head in world or (head[0],head[1]-1,head[2]) in world:
                        continue
                    ear = (head[0], head[1]+0.12, head[2])
                    r = max(dist(ear,p) for p in points)
                    if candidate is None or r < candidate[1]:
                        candidate = ear,r
        if candidate is not None and candidate[1] < 46:
            break
    if candidate is None:
        raise ValueError('no clear listening column near the note center')
    return candidate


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


def _merge_layout(worlds, sites, offsets, kind):
    """Apply rigid offsets and return one collision-checked placement candidate."""
    moved = [translate(w, p, o) for w, p, o in zip(worlds, sites, offsets)]
    merged, pts = {}, []
    for world, points in moved:
        if merged.keys() & world.keys():
            return None
        merged.update(world)
        pts.extend(points)
    # A note block must keep its top face clear after modules are merged.
    if any((x, y + 1, z) in merged for x, y, z, _times in pts):
        return None
    ear, radius = ear_radius(pts)
    lo, hi = bbox(merged)
    size = tuple(hi[i] - lo[i] + 1 for i in range(3))
    return dict(kind=kind, offsets=tuple(offsets), world=merged, sites=pts,
                ear=ear, radius=radius, size=size,
                volume=size[0] * size[1] * size[2], blocks=len(merged))


def candidates(worlds, sites, step=4, layer_gap=1):
    """Enumerate rigid Z serial and compact YZ 2x2 bank placements.

    Module interiors and their local event lists are never changed; only a
    whole-module translation is applied.  The YZ candidate puts alternating
    banks on two Y layers and advances Z after every pair, which is the
    smallest useful 2x2 packing primitive for multi-LR banks.
    """
    if len(worlds) != len(sites):
        raise ValueError('world/site bank count differs')
    if not worlds:
        return

    n = len(worlds)
    orders = (list(range(n)), list(reversed(range(n))))
    for order in orders:
        # Baseline: the old one-dimensional Z bank train.
        offsets = [None] * n
        z = 0
        for idx in order:
            lo, hi = bbox(worlds[idx])
            # The input diode is at local Y=0, its support at Y=-1.
            # Tap only solid (even Z) positions of the master spine.
            entry = z - lo[2]
            entry += entry % 2
            offsets[idx] = (0, 0, entry)
            z = entry + hi[2] + 1 + step
        candidate = _merge_layout(worlds, sites, offsets, 'z_serial')
        if candidate is not None:
            yield candidate

        # Compact YZ: two rigid banks share a Z row on separate Y decks.
        # One common upper bus. Leave the requested gap above every lower bank.
        offsets = [None] * n
        z = 0
        if n < 2:
            continue
        boxes = [bbox(w) for w in worlds]
        height = (max(boxes[i][1][1] for i in order[::2]) + layer_gap + 1
                  - min(boxes[i][0][1] for i in order[1::2]))
        upper = max(4, ((height + 3) // 4) * 4)
        if upper > 72:
            continue
        for pair_start in range(0, n, 2):
            pair = order[pair_start:pair_start + 2]
            row_depth = 0
            for lane, idx in enumerate(pair):
                lo, hi = boxes[idx]
                entry = z - lo[2]
                entry += entry % 2
                offsets[idx] = (0, upper * lane, entry)
                row_depth = max(row_depth, entry + hi[2] + 1 - z)
            z += row_depth + step
            if z & 1:
                z += 1
        candidate = _merge_layout(worlds, sites, offsets, 'yz_2x2')
        if candidate is not None:
            yield candidate


def placement_rank(candidate, *, radius_limit=46):
    """Rank audible rigid layouts before geometry cost, preferring radius<limit."""
    return (candidate['radius'] >= radius_limit,
            len(candidate['sites']), candidate['radius'], candidate['blocks'],
            candidate['volume'], candidate['kind'] != 'yz_2x2')
