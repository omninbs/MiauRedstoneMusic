"""Joint physical allocation after content recognition and port selection.

An integer column is a possible box at one attack on one wired voice. Its
incidence vector consumes a copy at every call and one slot on the fan. No
fragment lengths, timing windows or song identities are used for discovery.
"""
from collections import Counter
from math import isfinite


def capacity(body):
    peak = max(Counter(t for t,i,k in body.elements()).values(), default=0)
    return 3*((peak+2)//3)


def expand(parts):
    result = Counter()
    for body, calls in parts:
        for u in calls:
            result.update({(t+u,i,k): n for (t,i,k),n in body.items()})
    return result


def allocations(score, parts):
    """Compete on the original fan budget and with one large fan shortened."""
    caps = [capacity(b) for b,_ in parts]
    largest = caps.index(max(caps))
    trials = [(caps,False),(caps,True)]
    if caps[largest]>3:
        smaller = caps.copy()
        smaller[largest] -= 3
        trials.insert(0,(smaller,False))
    seen = [parts]
    for limits,pack in trials:
        group = joint_allocation(score,parts,limits=limits,pack=pack)
        if group and group not in seen:
            seen.append(group)
            yield group,limits,pack


def refine_joint(score, parts, incumbent, errors):
    """Rebuild real circuit candidates under the previous winner's ceilings."""
    from .branch_bank import BranchBank, coalesce
    from .content_lr import classify
    from .multi_lr import _route, place

    old,_,meta = incumbent
    boxes,blocks,reps,radius,volume,_,width = old
    best = incumbent
    if not parts or boxes!=sum(b.total() for b,_ in parts) or len(parts)<2:
        return best
    if expand(parts)!=score:
        raise ValueError('invalid incumbent before joint allocation')
    ceiling = dict(boxes=boxes,blocks=blocks,repeaters=reps,radius=radius,volume=volume)
    rank = (boxes,blocks*volume,blocks,reps,radius)
    chosen = parts
    for group,limits,pack in allocations(score,parts):
        count = sum(b.total() for b,_ in group)
        if count>rank[0]:
            continue
        banks = list(coalesce(group))
        if not 2<=len(banks)<=5:
            continue
        for b,_ in banks:
            if isinstance(b,BranchBank):
                b.spare_slots = pack
        for span in (width-1,width,width-2,width-3):
            try:
                layouts = _route(score,banks,span,0,preview_only=True)
            except ValueError as exc:
                errors.append(f'joint preview {span}: {exc}')
                continue
            for layout in layouts:
                try:
                    w,m = place(score,banks,span,0,layout=layout)
                except ValueError as exc:
                    errors.append(f'joint layout {span}: {exc}')
                    continue
                size = len(w)
                if (m['radius']>radius or m['volume']-size>volume-blocks or
                        size-count>blocks-boxes or size>blocks or m['volume']>volume):
                    continue
                repeaters = sum('repeater[' in state for state in w.values())
                key = (count,size*m['volume'],size,repeaters,m['radius'])
                if repeaters>reps or key>=rank:
                    continue
                if count!=len(m['sites']) or count!=sum('note_block[' in s for s in w.values()):
                    raise ValueError('joint assignment differs from built circuit')
                for k in ('previous_cost','row_limits','scheduler_kind','before_repack','exchanged_boxes'):
                    if k in meta:
                        m[k] = meta[k]
                m.update(width=span,clearance_pad=0,pack_delays=True,
                         content=dict(meta['content'],**classify(score,group)),
                         joint_allocation=dict(before=ceiling,saved_boxes=boxes-count,
                             limits=limits,pack=pack,solver='highspy',
                             voices=[dict(calls=s,before=a.total(),after=b.total(),
                                          removed=(a-b).total(),added=(b-a).total())
                                     for (a,s),(b,_) in zip(parts,group)]))
                rank = key
                best = (count,size,repeaters,m['radius'],m['volume'],0,span),w,m
                chosen = group
    from .phase_lr import refine_phase
    return refine_phase(score,chosen,best,errors)


def _joint_price(load, ticks, t):
    """Estimate the added diodes when splitting a run of 4-rt repeaters."""
    from bisect import bisect_left
    j = bisect_left(ticks,t)
    left = ticks[j-1] if j else 0
    j += bool(load[t])
    right = ticks[j] if j<len(ticks) else t
    extra = (t-left+3)//4+(right-t+3)//4-(right-left+3)//4
    if not load[t]:
        return 2+extra
    if load[t]==1:
        return 1+extra
    return 0.2 if load[t]%3==0 else 0


def joint_allocation(score, parts, *, limits=None, origins=None, ends=None, pack=False,
                     taper=None, aligned=None, reopen=None, content=None):
    """Return a verified competing assignment, or None if unavailable/infeasible.

    The optional solver is only needed for optimization. The incumbent stays
    independently routable when no solver is installed or the search times out.
    """
    try:
        import highspy as hs
    except ImportError:
        return None
    if not parts or not score or any(not b for b,_ in parts):
        return None
    if any(not s or s[0]!=0 or any(u>=v for u,v in zip(s,s[1:])) for _,s in parts):
        raise ValueError('calls must start at zero and increase strictly')
    limits = [capacity(b) for b,_ in parts] if limits is None else limits
    origins = [0]*len(parts) if origins is None else origins
    ends = [max(b)[0] for b,_ in parts] if ends is None else ends
    if any(len(seq)!=len(parts) for seq in (limits,origins,ends)):
        raise ValueError('one bound per voice required')
    if any(n<=0 for n in limits) or any(a>b for a,b in zip(origins,ends)):
        return None
    if taper and any(j<0 or j>=len(parts) or limits[j]<=3 for j in taper):
        raise ValueError('closing a lane requires a multi-row voice')

    # Equality constraints on the source multiset, then capacity constraints
    # on each (physical port, local attack). HiGHS consumes sparse columns.
    rows = {p:r for r,p in enumerate(score)}
    lower = list(score.values())
    upper = lower.copy()
    columns, costs, bounds = [],[],[]
    offsets, indices = [0],[]
    attacks = sorted(score.items())
    incumbent = sum(b.total() for b,_ in parts)
    epsilon = min(0.00001, 0.9/((11 if pack else 1)*incumbent))
    if content is not None:
        if aligned is not None:
            raise ValueError('content tie-break and fixed aligned fans are separate modes')
        chords, links = content
        # Each double call spends two source copies. The maximum discount
        # per copy is (7+8)*4/2 units, and packing adds at most 11 units.
        # Keep the entire spread of secondary costs below a single box.
        epsilon = min(epsilon,0.95/(41*score.total()))
    # Even if every event earns a link credit the discount stays below one
    # physical box. Price only actual adjacent calls on the same conductor.
    credit = min(0.00004, 0.8/score.total())
    if reopen not in (None,'links','diodes') or (reopen and aligned is None):
        raise ValueError('reopening a fan requires an alignment and a pricing mode')
    for j,(body,calls) in enumerate(parts):
        load = Counter(t for t,i,k in body.elements())
        ticks = sorted(load)
        fans = {}
        for p,n in attacks:
            t,i,k = p
            if not origins[j]<=t<=ends[j]:
                continue
            if any((t+u,i,k) not in rows for u in calls):
                continue
            if t not in fans:
                fans[t] = len(lower)
                lower.append(0)
                # After the last permitted fork, close the outer lane.
                # This is a wiring constraint, never a phrase boundary.
                upper.append(limits[j] - (3 if taper and j in taper and t>taper[j] else 0))
                if aligned is not None and not load[t]:
                    upper[-1] = min(upper[-1],3) if reopen else 0
            indices.extend(rows[t+u,i,k] for u in calls)
            indices.append(fans[t])
            offsets.append(len(indices))
            columns.append((j,p))
            bounds.append(n)
            # Break box-count ties in favour of previous assignments and
            # partially occupied fans. All tie breakers together cost <1 box.
            if aligned is not None:
                hits = sum(aligned.get((t+a,t+b,i,k),0)>0 for a,b in zip(calls,calls[1:]))
                if reopen=='diodes':
                    hits = hits*0.4-_joint_price(load,ticks,t)
                elif reopen and not load[t]:
                    hits -= 6
                costs.append(1-credit*hits + (0 if body[p] else credit/40))
            else:
                bonus = 0
                if content is not None and len(calls)==2:
                    u = t+calls[1]
                    bonus = 4*epsilon*(7*(chords[t]!=chords[u]) +
                                       8*(links.get((t,u,i,k),0)>0))
                costs.append(1 + (0 if body[p] else epsilon)
                             + (10*epsilon if pack and not load[t]%3 else 0) - bonus)
    if not columns:
        return None
    model = hs.HighsLp()
    model.num_col_ = len(columns)
    model.num_row_ = len(lower)
    model.col_cost_ = costs
    model.col_lower_ = [0]*len(columns)
    model.col_upper_ = bounds
    model.row_lower_ = lower
    model.row_upper_ = upper
    model.a_matrix_.format_ = hs.MatrixFormat.kColwise
    model.a_matrix_.start_ = offsets
    model.a_matrix_.index_ = indices
    model.a_matrix_.value_ = [1]*len(indices)
    model.integrality_ = [hs.HighsVarType.kInteger]*len(columns)
    solver = hs.Highs()
    for key,value in [('output_flag',False),('threads',1),('mip_rel_gap',0.00001),
                      ('mip_max_nodes',100),('time_limit',30.0)]:
        solver.setOptionValue(key,value)
    if solver.passModel(model)==hs.HighsStatus.kError or solver.run()==hs.HighsStatus.kError:
        return None
    solution = solver.getSolution()
    if not solution.value_valid or len(solution.col_value)!=len(columns):
        return None
    result = [(Counter(),s) for _,s in parts]
    for (j,p),v in zip(columns,solution.col_value):
        if not isfinite(v) or v < -1e-5 or abs(v-round(v))>1e-5:
            return None
        if round(v):
            result[j][0][p] = round(v)
    for (body,_),limit in zip(result,limits):
        if not body or max(Counter(t for t,i,k in body.elements()).values())>limit:
            return None
    if expand(result)!=score:
        return None
    return result
