"""Disjoint lag banks, fed from a single spine with folded replay edges."""
from collections import Counter, defaultdict
from math import dist

from .compact_main import build_main
from .dense_score import bands
from .physical import STONE, _put, _rep, _support, _nb
from .program import _launch
from .tree_select import _fold, _ramp, X
from ..render import world_bounds




def generic_plan(score, *, max_length=64, max_modules=8):
    """Select mutually-exclusive whole-column exact LR modules before legacy lag extraction."""
    from .generic_lr import columns_from_events, find_candidates, candidate_events, expand_candidate
    cols = columns_from_events(score)
    if not cols:
        return []
    rest = score.copy()
    chosen = []
    used_ticks = set()
    candidates = find_candidates(cols, min_length=2, max_length=min(max_length, len(cols)),
                                 min_repetitions=2, kinds=('exact',), max_candidates=512)
    origin = cols[0].tick
    for candidate in candidates:
        if len(chosen) >= max_modules:
            break
        occupied = {tick for call in candidate.calls for tick in range(call, call + candidate.length)}
        if used_ticks & occupied:
            continue
        relative_body = candidate_events(cols, candidate)
        if relative_body.total() * (len(candidate.calls) - 1) < max(4, score.total() // 100):
            continue
        expanded = Counter({(origin + column_index, inst, key): count
                            for (column_index, inst, key), count in expand_candidate(cols, candidate).items()})
        if any(expanded[key] > rest[key] for key in expanded):
            continue
        body_origin = origin + candidate.calls[0]
        body = Counter({(body_origin + rel, inst, key): count
                        for (rel, inst, key), count in relative_body.items()})
        rest -= expanded
        used_ticks |= occupied
        chosen.append((body, tuple(call - candidate.calls[0] for call in candidate.calls)))
    if rest:
        chosen.append((rest, [0]))
    return chosen


def extract(rest, copies):
    # Each multiplicity plane votes once. Rank by autocorrelation, then
    # consume actual occurrences (a middle attack cannot serve two pairs).
    masks = defaultdict(int)
    for (t, i, k), count in rest.items():
        for j in range(count):
            masks[i,k,j] |= 1 << t
    def votes(d):
        total = 0
        for bits in masks.values():
            pairs = bits & (bits >> d)
            total += (pairs if copies == 2 else pairs & (pairs >> (2*d))).bit_count()
        return total
    limit = min(512, (max(rest)[0]-min(rest)[0])//(copies-1))
    best = None
    for d in sorted(range(9, limit+1), key=votes, reverse=True)[:8]:
        available = rest.copy()
        body = Counter()
        for t,i,k in sorted(rest):
            if not available[t,i,k]:
                continue
            group = [(t+j*d,i,k) for j in range(copies)]
            n = min(available[p] for p in group)
            if n:
                body[t,i,k] = n
                for p in group:
                    available[p] -= n
        if body and (best is None or body.total() > best[0]):
            best = body.total(), body, list(range(0, copies*d, d)), +available
    return best


def plan(score, counts, *, use_generic=True):
    generic = generic_plan(score) if use_generic else []
    if len(generic) > 1:
        return generic
    rest = score.copy()
    modules = []
    for count in counts:
        if not rest:
            break
        trial = extract(rest, count)
        if trial and trial[0] >= max(1, score.total()//100):
            _, body, starts, rest = trial
            modules.append((body, starts))
    if rest:
        modules.append((rest, [0]))
    return modules


def place(score, modules, width, clearance_pad=18):
    # The lower deck carries only control signals. A parallel delay path
    # adds one replay; cascading gaps d and 2d yields four launches.
    rows = []
    z = lead = 0
    for body, starts in modules:
        tracks = bands(body, 160)
        edges = starts[1:2] + starts[2:3]
        spans = [4*max(1,(gap+191)//192)-2 for gap in edges]
        axis = z + sum(spans) + 2*len(spans)
        arrival = axis//2 + 4
        required = max(3*(i//2)+3-row[0][0] for i,row in enumerate(tracks))
        lead = max(lead, arrival + max(0, required))
        rows.append((z, axis, arrival, body, starts, tracks, spans))
        if len(rows)>1:
            prev = rows[-2]
            clearance = max(2, 6*((len(prev[5])-1)//2+len(tracks)//2)+clearance_pad)
            shift = max(0, prev[1]+clearance-axis)
            if shift:
                axis += shift
                arrival += shift//2
                lead = max(lead, arrival+max(0,required))
                rows[-1] = (z+shift,axis,arrival,body,starts,tracks,spans)
        z = axis+2
    w = {(x+X,y,q):s for (x,y,q),s in _launch().items()}
    for q in range(rows[-1][0]+1):
        _put(w,(X,0,q),STONE if q%2==0 else _rep('north'))
    sites, routes = [], []
    restored = Counter()
    for z, axis, arrival, body, starts, tracks, spans in rows:
        _put(w,(-9,0,z),_rep('west'))
        _put(w,(-8,0,z),STONE)
        for gap,span in zip(starts[1:],spans):
            timer = {}
            _fold(timer,z,z+span,gap+span//2,(span+2)//4,1)
            for (x,y,q),s in timer.items():
                _put(w,(x+2,y,q),s)
            for j in range(1,span+1):
                _put(w,(-8,0,z+j),_rep('north') if j%2 else STONE)
            _put(w,(-8,0,z+span+1),_rep('north'))
            _put(w,(-8,0,z+span+2),STONE)
            z += span+2
        _ramp(w,axis,4)
        points = []
        bank, delay, info = build_main(body,width,lead-arrival,sites=points,tracks=tracks,layer_pitch=3)
        for (x,y,q),s in bank.items():
            _put(w,(x,y+4,q+axis),s)
        lookup = {_nb((i,k)):(i,k) for t,i,k in body}
        for x,y,q,(t,) in points:
            tone = lookup[bank[x,y,q]]
            times = [t+u for u in starts]
            restored.update((v,*tone) for v in times)
            sites.append([x,y+4,q+axis,times])
        routes.append(dict(starts=starts,axis=axis,arrival_rt=arrival,delay_rt=delay,bank=info))
    if restored != score:
        raise ValueError('physical site schedule differs from source')
    _support(w)
    ear = tuple((min(c)+max(c))/2 for c in list(zip(*sites))[:3])
    radius = max(dist(ear,p[:3]) for p in sites)
    bounds = world_bounds(w)
    return w, dict(bounds, lever=(X-2,0,0), lead_gt=2*(lead+1),sound_lead_gt=2*lead+1,
                   sites=sites,bulbs=[],ear=ear,radius=radius,notes=score.total(),blocks=len(w),
                   event_count_exact=True,routes=routes,shared_modules=sum(len(s)>1 for _,s in modules),
                   shared_events=sum(b.total()*len(s) for b,s in modules if len(s)>1),
                   scheduler_kind='single spine + cascaded folded replay edges')


def compile_multi(score, errors):
    best = None
    candidate_sets = []
    generic = generic_plan(score)
    if len(generic) > 1:
        candidate_sets.append(('generic', generic))
    for counts in ((4,2,2),(2,2,2)):
        candidate_sets.append((counts, plan(score, counts, use_generic=False)))
    for counts, modules in candidate_sets:
        # Only the unchanged full-clearance deployment is selected here.
        # Smaller spacing trials are archived as geometry experiments and are
        # not eligible until replay confirms their changed timing paths.
        for width in (40,56,72):
            pad=18
            try:
                w,m = place(score,modules,width,pad)
            except ValueError as exc:
                errors.append(f'{counts}/{width}/{pad}: {exc}')
                continue
            rank = (len(m['sites']),m['radius']>=46,m['radius'],len(w),m['volume'])
            if best is None or rank < best[0]:
                best = rank,w,m
        if len(modules)==1 and len(modules[0][1])==1:
            break
    if not best:
        raise ValueError('no routable replay banks: '+str(errors))
    return best[1:]
