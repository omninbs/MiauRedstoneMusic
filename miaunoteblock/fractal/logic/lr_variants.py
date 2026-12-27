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
