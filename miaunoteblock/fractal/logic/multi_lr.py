"""Disjoint lag banks, fed from a single spine with folded replay edges."""
from collections import Counter, defaultdict

from .compact_main import build_main
from .alternating_bank import AlternatingBank, split_alternating
from .finite_bank import FiniteBank, split_finite
from .branch_bank import BranchBank, coalesce
from .dense_score import bands, delay_tracks, compact_tracks
from .replay_cost import economy_plans
from .physical import STONE, _put, _rep, _support, _nb
from .program import _launch, _taps
from .tree_select import _fold, _ramp, X
from .placement import candidates as placement_candidates, placement_rank, _merge_layout, listening_position
from ..render import world_bounds




def generic_plan(score, *, max_length=None, max_modules=8):
    """The legacy length hint does not constrain score recognition."""
    from .content_lr import exact_modules
    return exact_modules(score,max_modules)


def extract(rest, copies):
    # Each multiplicity plane votes once. Rank by autocorrelation, then
    # consume actual occurrences (a middle attack cannot serve two pairs).
    if copies not in (2, 4, 8, 16):
        raise ValueError('expected 2, 4, 8 or 16 calls')
    masks = defaultdict(int)
    for (t, i, k), count in rest.items():
        for j in range(count):
            masks[i,k,j] |= 1 << t
    def votes(d):
        total = 0
        for bits in masks.values():
            pairs = bits & (bits >> d)
            if copies >= 4:
                pairs &= pairs >> (2*d)
            if copies >= 8:
                pairs &= pairs >> (4*d)
            if copies >= 16:
                pairs &= pairs >> (8*d)
            total += pairs.bit_count()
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
    if len(generic)>1 or (generic and len(generic[0][1])>1):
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


def _upper_delay(height):
    # Two Z steps plus one glass climb (3 rt) and X return (4 rt) per stage.
    return 2 + 7*((height+23)//24) if height else 0


def _spines(w, entries, *, forward=False):
    for (x,y,z),state in _launch().items():
        _put(w, (X+x,y,z), state)
    upper = max(y for x,y,z in entries)
    # If the upper trunk has no early taps, turn toward them at Z=4.
    # Skip four cells and put the two missing ticks on the X return.
    start = 4 if forward and upper and min(z for _,y,z in entries if y==upper)>=4 else 0
    if upper:
        # Rise away from the music, then return two rows apart over the lever.
        end = X
        for base in range(0, upper, 24):
            ramp = {}
            height = min(24, upper-base)
            _ramp(ramp, 2, height)
            end -= 8
            for (x,y,z), state in ramp.items():
                mirrored = state.replace('east','TEMP').replace('west','east').replace('TEMP','west')
                _put(w, (end-x,y+base,z), mirrored)
            _put(w, (end,base+height,2), STONE)
        _put(w, (end,upper,3 if start else 1), _rep('north' if start else 'south'))
        for x in range(end, X):
            _put(w, (x,upper,start), STONE if (x-X)%2 == 0 else
                 _rep('west',3 if start and x==end+1 else 1))
    for level in {0, upper}:
        last = max(z for x,y,z in entries if y == level)
        if not level and upper:
            last = max(2, last)
        for z in range(start if level else 0,last+1):
            _put(w, (X,level,z), STONE if z%2 == 0 else _rep('north'))
    for x,y,z in entries:
        if w.get((x-1,y,z)) != STONE or w.get((x,y,z)) != _rep('west'):
            raise ValueError('bank input diode has no spine tap')


def _fold_edges(starts):
    """Each isolated bypass doubles the existing calls, shifted by its gap."""
    calls = [0]
    edges = []
    while len(calls) < len(starts):
        gap = starts[len(calls)]
        edges.append(gap)
        calls += [t + gap for t in calls]
    return edges if calls == list(starts) else None


def _replay_kind(starts):
    if (not starts or starts[0] != 0 or any(type(t) is not int for t in starts)
            or any(b-a < 9 for a,b in zip(starts, starts[1:]))):
        raise ValueError('bank calls must start at zero and allow 9 rt for pulse separation')
    if _fold_edges(starts) is not None:
        return 'folded'
    return 'taps'


def _translate_bank(info,dx,dy,dz):
    for key in ('gates','bulbs','outputs','feedback','gray_readers','deck_outputs','pistons'):
        if key in info:
            info[key] = [(x+dx,y+dy,z+dz) for x,y,z in info[key]]
    if 'muted' in info:
        info['muted'] = [(x+dx,y+dy,z+dz,ts) for x,y,z,ts in info['muted']]


def place(score, modules, width, clearance_pad=18, placement_kind=None, *, layout=None,
          return_limit=8):
    return _route(score,modules,width,clearance_pad,placement_kind,layout=layout,
                  return_limit=return_limit)


def _route(score, modules, width, clearance_pad, placement_kind=None, *, layout=None,
           preview_only=False,return_limit=8):
    """Build each replay bank as a rigid control+bank module, then pack modules.

    The folded replay timers, their local input diode, the 4-block control ramp,
    and the compact note bank are constructed together before any translation.
    Placement therefore moves the real bank geometry instead of merely sorting
    the old Z-serial rows.
    """
    if not modules:
        raise ValueError('no replay banks')

    tight = clearance_pad == 0
    shared = any(isinstance(b,BranchBank) and b.shared_pickup for b,_ in modules)
    deck = max((b.shared_deck for b,_ in modules if isinstance(b,BranchBank)),default=0)
    overhang = max((b.overhang for b,_ in modules if isinstance(b,BranchBank)),default=0)
    pack = compact_tracks if any(isinstance(b,BranchBank) for b,_ in modules) else delay_tracks
    specs = []
    for body, starts in modules:
        tree = isinstance(body, BranchBank)
        specialized = isinstance(body, (AlternatingBank, FiniteBank, BranchBank))
        tracks = [] if specialized else (pack(body) if tight else bands(body, 160))
        kind = _replay_kind(starts)
        if tree and body.clock:
            kind = 'counter'
        edges = _fold_edges(starts) if kind == 'folded' else ()
        budget = max(192, width*8) if tight else 192
        spans = [4*max(1,(gap+budget-1)//budget)-2 for gap in edges]
        axis = sum(spans) + 2*len(spans)
        arrival_local = axis//2 + (1 if tree else 4) + (kind == 'taps')
        required = (body.required(starts) if tree else body.required() if specialized else
                    max((3*(i//2)+3-tight-row[0][0] for i,row in enumerate(tracks)), default=0))
        specs.append(dict(body=body, starts=starts, tracks=tracks, spans=spans, edges=edges, kind=kind,
                          axis=axis, arrival_local=arrival_local, required=required))

    def build_module(spec, delay):
        body, starts = spec['body'], spec['starts']
        axis, spans = spec['axis'], spec['spans']
        local = {}
        z = 0
        _put(local,(-9,0,0),_rep('west'))
        dx = 0
        if spec['kind'] == 'taps':
            # Rotate the isolated OR return along Z, with its output two blocks east.
            taps = {}
            _taps(taps, 0, 0, starts, 4)
            directions = {'west':'north', 'east':'south', 'north':'west'}
            for (u,y,v),state in taps.items():
                for old,new in directions.items():
                    if old in state:
                        state = state.replace(old,new)
                        break
                _put(local,(-8+v,y,u),state)
            dx = 2
        else:
            _put(local,(-8,0,0),STONE)
        for gap,span in zip(spec['edges'],spans):
            timer = {}
            _fold(timer,z,z+span,gap+span//2,(span+2)//4,1)
            for (x,y,q),state in timer.items():
                _put(local,(x+2,y,q),state)
            for j in range(1,span+1):
                _put(local,(-8,0,z+j),_rep('north') if j%2 else STONE)
            _put(local,(-8,0,z+span+1),_rep('north'))
            _put(local,(-8,0,z+span+2),STONE)
            z += span+2
        if isinstance(body, BranchBank):
            dx -= 8
            if local.pop((dx,0,axis)) != STONE:
                raise ValueError('missing copper controller input')
            dy = 0
        else:
            _ramp(local,axis,4,dx)
            dy = 4
        if isinstance(body, (AlternatingBank, FiniteBank, BranchBank)):
            bank, raw_points, info = (body.emit(starts,delay,width) if isinstance(body, BranchBank)
                                      else body.emit(starts,delay))
            for (x,y,q),state in bank.items():
                _put(local,(x+dx,y+dy,q+axis),state)
            points = [(x+dx,y+dy,q+axis,times) for x,y,q,times in raw_points]
            _translate_bank(info,dx,dy,axis)
            target = body.expand(starts)
            lookup = {_nb((i,k)):(i,k) for t,i,k in target}
            actual = Counter((t,*lookup[local[x,y,z]]) for x,y,z,times in points for t in times)
            if actual != target:
                raise ValueError('logic bank sites differ from expanded calls')
            return _support(local),points,actual,delay,info
        raw_points = []
        bank, actual_delay, info = build_main(body,width,delay,sites=raw_points,
                                               tracks=spec['tracks'],layer_pitch=3,tight_fan=tight,
                                               shared_pickup=shared,spare_slots=shared,
                                               overhang=min(return_limit,overhang),
                                               shared_deck=bool(deck and len(spec['tracks'])>=deck))
        if 'deck_tap' in info:
            u,h,v = info.pop('deck_tap')
            info.update(deck_outputs=[(u+dx-1,h+4,v+axis)],deck_index=0)
        lookup = {_nb((i,k)):(i,k) for t,i,k in body}
        points = []
        restored = Counter()
        for (x,y,q),state in bank.items():
            _put(local,(x+dx,y+4,q+axis),state)
        for x,y,q,(t,) in raw_points:
            tone = lookup[bank[x,y,q]]
            times = [t+u for u in starts]
            restored.update((v,*tone) for v in times)
            points.append((x+dx,y+4,q+axis,times))
        _support(local)
        return local, points, restored, actual_delay, info

    # Preview at each bank's minimum local compensation so packing reflects the
    # actual control ramp and bank envelope rather than a body-only proxy.
    if preview_only:
        from .repack import outlines
        return outlines([build_module(spec,max(0,spec['required']))[:2] for spec in specs],specs)
    if layout is None:
        previews, preview_sites = [], []
        for spec in specs:
            local, points, _restored, _delay, _info = build_module(spec, max(0,spec['required']))
            previews.append(local)
            preview_sites.append(points)
        layouts = placement_candidates(previews, preview_sites,
                                            step=0 if tight else max(2,clearance_pad),
                                            layer_gap=max(1,clearance_pad//3))
        if placement_kind is not None:
            layouts = (item for item in layouts if item['kind'] == placement_kind)
        preview = min(layouts,key=placement_rank,default=None)
        if preview is None:
            raise ValueError('no collision-free bank placement')
        preview = {k:preview[k] for k in ('kind','offsets')}
        del previews,preview_sites,layouts
    else:
        preview = layout

    arrivals = [spec['arrival_local'] + dz//2 + _upper_delay(dy)
                for spec,(_,dy,dz) in zip(specs,preview['offsets'])]
    lead = max(arrival + max(0,spec['required']) for arrival,spec in zip(arrivals,specs))

    final_worlds, final_sites, restored_parts, route_parts = [], [], [], []
    for spec,arrival in zip(specs,arrivals):
        local, points, restored, delay, info = build_module(spec, lead-arrival)
        final_worlds.append(local)
        final_sites.append(points)
        restored_parts.append(restored)
        route_parts.append((delay,info))
    # The delay budget belongs to these exact ports. Never re-rank after wiring.
    if layout is not None:
        from .repack import separated
        if not separated(final_worlds,preview['offsets']):
            raise ValueError('insufficient clearance after delay compensation')
    packed = _merge_layout(final_worlds, final_sites, preview['offsets'], preview['kind'])
    if packed is None:
        raise ValueError('final bank placement collides')

    w = dict(packed['world'])
    offsets = packed['offsets']
    entries = [(-9+dx,dy,dz) for dx,dy,dz in offsets]
    _spines(w, entries,forward=bool(layout and layout.get('forward')))

    restored = Counter()
    routes = []
    for i,(spec,(delay,info),offset,entry) in enumerate(zip(specs,route_parts,offsets,entries)):
        restored.update(restored_parts[i])
        dx,dy,dz = offset
        _translate_bank(info,dx,dy,dz)
        arrival = arrivals[i]
        routes.append(dict(starts=spec['starts'], axis=spec['axis']+dz, replay=spec['kind'],
                           arrival_rt=arrival, delay_rt=delay, bank=info,
                           offset=offset, entry=entry, deck_y=dy))
    if restored != score:
        raise ValueError('physical site schedule differs from source')
    _support(w)
    if any((x,y+1,z) in w for x,y,z,_times in packed['sites']):
        raise ValueError('packed bank blocks note top clearance')
    sites = [list(p) for p in packed['sites']]
    ear, radius = listening_position(w, sites, packed['ear'], packed['radius'])
    bounds = world_bounds(w)
    branches = [i for i,route in enumerate(routes) if route['bank'].get('layout') in ('alternating','shutter')]
    return w, dict(bounds, lever=(X-2,0,0), lead_gt=2*(lead+1),sound_lead_gt=2*lead+1,
                   alternating_routes=branches,
                   copper_routes=[i for i,r in enumerate(routes) if r['bank'].get('layout')=='copper_tree'],
                   finite_routes=[i for i,r in enumerate(routes) if r['bank'].get('layout')=='finite'],
                   sites=sites,bulbs=[],ear=ear,radius=radius,notes=score.total(),blocks=len(w),
                   ear_requires_flight=(ear[0],round(ear[1])-2,ear[2]) not in w,
                   event_count_exact=True,routes=routes,
                   shared_modules=sum(len(s)>1 or isinstance(b,FiniteBank) for b,s in modules),
                   shared_events=sum(len(ts) for x,y,z,ts in sites if len(ts)>1),
                   bank_pack_kind=packed['kind'],bank_pack_offsets=offsets,
                   bank_pack_volume=packed['volume'],
                   scheduler_kind='rigid packed replay banks + local control ramps')


def improve_content(score, incumbent, selected, limits, errors):
    """Reallocate actual chord copies, then compare whole physical layouts."""
    from .content_lr import ContentIndex, allocate, content_ports, content_plans, classify
    index = ContentIndex(score)
    ports = Counter()
    votes,analysis = content_ports(score,ports)
    calls = [list(s) for b,s in selected if len(s)>1]
    # The old plan supplies an electrical budget. Musical landmarks supply
    # alternative ports, including calls outside the old lag search range.
    ranked = [d for d,n in votes.most_common() if d>=9]
    limits = tuple(limits[:len(calls)])
    ceiling = incumbent[0][:3] if incumbent else (float('inf'),)*3
    width = incumbent[2]['width'] if incumbent else 56
    def trials():
        if not calls:
            return
        yield calls,limits
        for j in range(len(calls)):
            yield calls,(*limits[:j],limits[j]+1,*limits[j+1:])
            if j and limits[j-1]==limits[j]:
                yield calls,(*limits[:j-1],limits[j-1]+1,limits[j]+1,*limits[j+1:])
        if len(calls[-1])==2:
            for gap in ranked[:5]:
                if [0,gap] not in calls:
                    yield calls[:-1]+[[0,gap]],limits
        # A content anchor can drive the root even when the original
        # longest bank used a different clock or could only use taps.
        for gap in [d for d in ranked if 43<=d<=150][:3]:
            if gap!=calls[0][1]:
                patterns = [[j*gap for j in range(len(s))] if s[1]==calls[0][1] else s
                            for s in calls]
                yield patterns,limits

    def proposals():
        for patterns,budget in trials():
            yield allocate(index,score,patterns,budget),budget,'reallocation'
        for parts in content_plans(index,score,ports):
            yield parts,None,'content'

    best = incumbent
    winner = None
    seen = set()
    for parts,budget,source in proposals():
        boxes = sum(b.total() for b,_ in parts)
        if (best and boxes>best[0][0]) or not any(len(s)>1 for _,s in parts):
            continue
        signature = tuple((tuple(s),tuple(b.items())) for b,s in parts)
        if signature in seen:
            continue
        seen.add(signature)
        group = list(coalesce(parts))
        for span in dict.fromkeys((width,width+2,width-2,width+4,width-4,width-8,width-12)):
            try:
                world,m = place(score,group,span,0)
            except ValueError as exc:
                errors.append(f'content {budget}/{span}: {exc}')
                continue
            if m['radius']>=46 or len(world)>ceiling[1]:
                continue
            repeaters = sum('repeater[' in s for s in world.values())
            if repeaters>ceiling[2] or len(world)-boxes>ceiling[1]-ceiling[0]:
                continue
            if boxes!=len(m['sites']) or boxes!=sum('note_block[' in s for s in world.values()):
                raise ValueError('physical content allocation count mismatch')
            rank = (boxes,len(world),repeaters,m['radius'],m['volume'],0,span)
            if best and rank>=best[0]:
                continue
            patterns = [s for _,s in parts if len(s)>1]
            details = dict(analysis,**classify(score,parts),proposal=source,
                           port_votes=[[s[1],votes[s[1]]] for s in patterns],
                           pattern_votes=[ports[tuple(s)] for s in patterns])
            m.update(width=span,clearance_pad=0,row_limits=budget,pack_delays=True,
                     previous_cost=ceiling if incumbent else None,content=details,
                     scheduler_kind='shared copper clock and selectors' if m['copper_routes']
                                    else 'content replay banks')
            best = rank,world,m
            winner = parts
    if winner and 1<len(winner)<=7:
        from .repack import refine
        best = refine(score,winner,best,errors)
    return best


def compile_multi(score, errors):
    best_in_radius = None
    selected = None
    best_over_radius = None
    candidate_sets = []
    generic = generic_plan(score)
    if len(generic)>1 or (generic and len(generic[0][1])>1):
        candidate_sets.append(('generic', generic))
    for counts in ((4,2,2),(2,2,2),(4,),(2,)):
        modules = plan(score, counts, use_generic=False)
        if not any(modules == existing for _,existing in candidate_sets):
            candidate_sets.append((counts, modules))
    # Reuse the strongest four-call period as a seed. Shared and changing
    # voices may overlap on the same tick. The remaining score stays routable.
    seed = next((s for counts, group in candidate_sets if counts == (4,2,2)
                 for _,s in group if len(s)==4), None)
    if seed:
        split = split_alternating(score, seed)
        if split:
            bank, rest = split
            group = [(bank,seed)] + plan(rest,(4,2,2),use_generic=False)
            candidate_sets.append(('alternating',group))
            from .shutter import ShutterBank
            shutter = ShutterBank(bank.common,bank.left,bank.right)
            if next(shutter.layouts(seed,bank.required()),None) is not None:
                candidate_sets.append(('shutter',[(shutter,seed),*group[1:]]))
    finite = split_finite(score)
    if finite:
        bank, rest = finite
        candidate_sets.append(('finite',[(bank,[0])] + plan(rest,(4,2,2),use_generic=False)))
    for counts, modules in candidate_sets:
        if best_in_radius and sum(b.total() for b,_ in modules) > best_in_radius[0][0]:
            continue
        for width in (40,56,72):
            for pad in (2,4,6,8,12,18):
                try:
                    w,m = place(score,modules,width,pad)
                except ValueError as exc:
                    errors.append(f'{counts}/{width}/{pad}: {exc}')
                    continue
                if any((x,y+1,z) in w for x,y,z,_times in m['sites']):
                    errors.append(f'{counts}/{width}/{pad}: blocked note block')
                    continue
                m['clearance_pad'] = pad
                m['width'] = width
                rank = (len(m['sites']),len(w),sum('repeater[' in s for s in w.values()),
                        m['radius'],m['volume'],pad,width)
                bucket = best_in_radius if m['radius'] < 46 else best_over_radius
                if bucket is None or rank < bucket[0]:
                    candidate = (rank,w,m)
                    if m['radius'] < 46:
                        best_in_radius = candidate
                    else:
                        best_over_radius = candidate
    # Keep the original in-range plan as a ceiling on both physical costs.
    # The new search can reduce either without creating a regression in the other.
    # Equal relative improvements to the two counts have equal weight.
    baseline = best_in_radius[0][:2] if best_in_radius else None
    if score and max(score)[0]-min(score)[0] >= 9:
        seed = plan(score,(16,8,4,2,2,2),use_generic=False)
        trials = sorted(economy_plans(score,seed),key=lambda p:p[0])
        for (_,boxes),limits,modules in trials[:8]:
            if baseline and boxes > baseline[0]:
                continue
            for width in (48,52,56,60,64,68,72,40):
                try:
                    w,m = place(score,modules,width,0)
                except ValueError as exc:
                    errors.append(f'row limits {limits}/{width}: {exc}')
                    continue
                if m['radius'] >= 46:
                    continue
                notes = sum('note_block[' in state for state in w.values())
                if notes != len(m['sites']) or (baseline and (notes>baseline[0] or len(w)>baseline[1])):
                    continue
                repeaters = sum('repeater[' in state for state in w.values())
                rank = (notes,len(w),repeaters,m['radius'],m['volume'],0,width)
                if best_in_radius:
                    old = best_in_radius[0]
                    if (notes*len(w),rank) >= (old[0]*old[1],old):
                        continue
                m.update(width=width,clearance_pad=0,row_limits=limits,
                         pack_delays=True,previous_cost=baseline)
                best_in_radius = rank,w,m
                selected = modules,limits
    if score:
        best_in_radius = improve_content(score,best_in_radius,*(selected or ([],())),errors)
        # Only complete finite programs fit this controller. This guard
        # concerns the physical clock, never the edited phrase boundaries.
        if max(score)[0]<32*150:
            from .aligned_gray import refine_gray
            best_in_radius = refine_gray(score,best_in_radius,errors)
    best = best_in_radius or best_over_radius
    if not best:
        raise ValueError('no routable replay banks: '+str(errors))
    return best[1:]
