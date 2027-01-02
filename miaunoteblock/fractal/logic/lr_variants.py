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
    return finish_variant(parts,middle,pool)


def finish_variant(parts,middle,pool):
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


def fill_port(bank, pool, capacity, price):
    """Find all partial chords before pricing the additional physical rail.

    The existing wire is sunk cost. Each additional four ticks consumes at
    least one repeater and its support. Retain the most profitable endpoint.
    """
    from .content_lr import ContentIndex
    available = Counter({(t-bank.start,i,k):n for (t,i,k),n in pool.items()
                         if t>=bank.start and n})
    used = Counter(t for t,i,k in bank.notes.elements())
    additions = ContentIndex(available).shared(available,[0,bank.gap],capacity,occupied=used)
    end = max(bank.notes)[0]
    best = (0,0,end)
    saved = 0
    for t,chord in sorted(roll(additions).items()):
        saved += chord.total()
        extra = (max(0,t-end)+3)//4
        best = max(best,(saved*price-extra,saved,t))
    take = Counter({p:n for p,n in additions.items() if p[0]<=best[2]})
    pool.subtract(replace(bank,notes=take).expanded())
    return replace(bank,notes=bank.notes+take)


def content_variant(mined, middle, price):
    parts = list(mined)
    pool = parts[2]-middle.expanded()
    parts[5] = fill_port(parts[5],pool,2,2)
    middle = fill_port(middle,pool,6,4)
    parts[6] = fill_port(parts[6],pool,9,18)
    approach = parts[7]
    cap = max(col.total() for col in roll(approach.notes).values())
    parts[7] = fill_port(approach,pool,cap,price)
    return finish_variant(parts,middle,pool)


def reassign_staggered(candidate, middle, *, close_outer=False, source_score=None):
    """Share tone copies across existing taps using their absolute origins.

    Keep the alternating terminal and the two copper loops intact. The late
    replay trades its third rail for extra reach on two rails. The approach
    can extend by 1.5 or 2 physical replay periods.
    """
    from .joint_lr import capacity, expand, joint_allocation
    voices = [middle,candidate[6],candidate[7]]
    residual = candidate[2]-middle.expanded()
    if not residual or capacity(voices[1].notes)<=3:
        return
    group = [(Counter({(t+b.start,i,k):n for (t,i,k),n in b.notes.items()}),[0,b.gap])
             for b in voices]+[(residual,[0])]
    limits = [capacity(b) for b,_ in group]
    limits[1] -= 3
    ends = [max(b)[0] for b,_ in group]
    ends[0] += middle.gap
    ends[1] = ends[-1]-voices[1].gap
    origins = [b.start for b in voices]+[0]
    score = expand(group)
    # Stop the outer rail before the main rail and let the approach take
    # additional shared chords. Both physical calls are already fixed.
    budgets = [(3,None),(4,None)]
    content = None
    if close_outer:
        late = voices[1]
        budgets = [(4,{1:late.start+n*late.gap//4}) for n in (9,8,7)]
        if source_score is not None:
            from .aligned_lr import edited_links
            # Compare the full chords before any voices were peeled off.
            content = roll(source_score),edited_links(source_score)
    for reach,taper in budgets:
        ends[2] = max(group[2][0])[0]+reach*voices[2].gap//2
        chosen = joint_allocation(score,group,origins=origins,limits=limits,ends=ends,
                                  pack=True,taper=taper,content=content)
        if not chosen or sum(v.total() for v,_ in chosen)>sum(v.total() for v,_ in group):
            continue
        parts = list(candidate)
        centre,parts[6],parts[7] = [
            replace(bank,notes=Counter({(t-bank.start,i,k):n for (t,i,k),n in body.items()}))
            for bank,(body,_) in zip(voices,chosen)]
        parts[2] = chosen[-1][0]+centre.expanded()
        yield tuple(parts),centre


def exchange_variant(candidate, middle, reverse=False):
    """Match the remaining voices across staggered, already clocked inputs."""
    from .repack import pair_exchanges
    parts = list(candidate)
    banks = [middle,parts[6],parts[7]]
    absolute = [(Counter({(t+b.start,i,k):n for (t,i,k),n in b.notes.items()}),[0,b.gap])
                for b in banks]
    remaining = parts[2]-middle.expanded()
    group = pair_exchanges(absolute+[(remaining,[0])],reverse,
                           origins=[b.start for b in banks])
    if len(group)!=4:
        return candidate,middle
    middle,parts[6],parts[7] = [
        replace(b,notes=Counter({(t-b.start,i,k):n for (t,i,k),n in body.items()}))
        for b,(body,_) in zip(banks,group)]
    parts[2] = group[-1][0]+middle.expanded()
    return tuple(parts),middle


def branch_candidates(song, limit=8):
    """Collect verifiable LR branch fallbacks without pretending they are emitted.

    Equal-window logic candidates come from ``plan_modules``. Variable-length
    candidates are additionally rebuilt as IR + shared physical blueprints and
    only kept when expanding the IR is a subset of the original detailed events.
    The returned structure is JSON-friendly; blueprint worlds stay internal and
    are summarized by block counts because trigger wiring is still pending.
    """
    from .module_plan import build_variable_module_ir, plan_modules
    from .variable_ir import expand_variable_branch_ir

    plan = plan_modules(song)
    logic = []
    for item in plan.get('candidates', ()):
        if not item.get('regions'):
            continue
        logic.append({
            'activation_ticks': list(item['activation_ticks']),
            'length': item['length'],
            'regions': item['regions'],
            'status': item.get('status'),
            'saved_notes': item['cost']['saved_notes'],
            'net_blocks': item['cost']['net_blocks'],
            'capacity_known': item['cost']['capacity_known'],
        })
        if len(logic) >= limit:
            break

    source = Counter((n.tick, n.instrument, n.key, n.velocity, n.panning,
                      n.layer, getattr(n, 'pitch', 0)) for n in song.notes)
    variable = []
    variable_source = sorted(plan.get('variable_candidates', ()),
                             key=lambda item: (
                                 -item.get('shared_length', 0),
                                 -min(item.get('notes_a', 0), item.get('notes_b', 0)),
                                 item.get('empty_branch_ticks', 0),
                                 item.get('a', 0), item.get('b', 0)))
    for item in variable_source:
        # Two calls may not overlap in absolute time: otherwise a phrase event
        # could be counted twice and the static call schedule cannot represent
        # independent repetitions losslessly.
        if item['a'] + item['len_a'] > item['b']:
            continue
        # VariableSegment may include a few mismatched ticks. The physical IR
        # starts from an exact shared window inside the two proposed fragments.
        ir = None
        for min_shared in range(min(6, item['shared_length']), 0, -1):
            ir = build_variable_module_ir(song, item['a'], item['len_a'],
                                          item['b'], item['len_b'],
                                          min_shared=min_shared,
                                          physical=True, shared_blueprint=True)
            if ir is not None:
                break
        if ir is None:
            continue
        expanded = expand_variable_branch_ir(ir)
        # A candidate counts as verified only if its two branch calls expand to
        # exactly the detailed source windows, including note multiplicity and
        # per-note metadata. A mere subset match can hide dropped notes.
        expected = Counter()
        for note in song.notes:
            if (item['a'] <= note.tick < item['a'] + item['len_a']
                    or item['b'] <= note.tick < item['b'] + item['len_b']):
                expected[(note.tick, note.instrument, note.key, note.velocity,
                          note.panning, note.layer, getattr(note, 'pitch', 0))] += 1
        if expanded != expected:
            continue
        blueprint = ir['shared_blueprint']
        variable.append({
            'kind': ir['kind'],
            'activations': list(ir['activations']),
            'lengths': [item['len_a'], item['len_b']],
            'shared': dict(ir['shared']),
            'empty_branch_count': ir['empty_branch_count'],
            'verified': True,
            'matched_events': expanded.total(),
            'reuse_value': max(0, blueprint['shared']['note_blocks']
                               * (len(ir['branches']) - 1)
                               - sum(candidate['report'].get('blocks', 0)
                                     for candidate in ir['physical_candidates'])),
            'source_candidate': dict(item),
            'shared_blueprint': {
                'blocks': len(blueprint['world']),
                'shared': dict(blueprint['shared']),
                'tails': [{k: tail[k] for k in ('call_index', 'empty',
                                                'activation_tick', 'note_blocks')}
                          for tail in blueprint['tails']],
                'collisions': blueprint['collisions'],
                'trigger_edges_pending': blueprint['trigger_edges_pending'],
                'shared_hardware': blueprint['shared_hardware'],
                'estimate_kind': blueprint['estimate_kind'],
            },
            'physical_candidates': [
                {'call_index': candidate['call_index'],
                 'activation_tick': candidate['activation_tick'],
                 'empty_tail': candidate['empty_tail'],
                 'report': candidate['report'],
                 'shared_hardware': candidate['shared_hardware'],
                 'estimate_kind': candidate['estimate_kind']}
                for candidate in ir['physical_candidates']
            ],
        })
        if len(variable) >= limit:
            break

    return {
        'variable': variable,
        'logic': logic,
        'candidate_count': plan.get('candidate_count', 0),
        'variable_candidate_count': len(plan.get('variable_candidates', ())),
        'selected_modules': len(plan.get('modules', ())),
        'verification': plan.get('verification'),
    }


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
