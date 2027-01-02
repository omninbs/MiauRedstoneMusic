"""Lower residual common tones onto a spare rail and price the entire build."""
from collections import Counter

from .branch_bank import BranchBank, coalesce
from .content_lr import classify, linked_ports
from .joint_lr import capacity, expand, joint_allocation


def proposals(score, parts):
    """Trade one residual rail for a shared port, then try closing an outer rail."""
    rest,calls = parts[-1]
    if list(calls)!=[0]:
        return
    cap = [capacity(b) for b,s in parts]
    votes = linked_ports(rest,parts)
    if votes and cap[-1]>3 and len(list(coalesce(parts)))<5:
        gap,n = votes.most_common(1)[0]
        seed = parts[:-1]+[(rest,[0,gap]),parts[-1]]
        limits = cap[:-1]+[3,cap[-1]-3]
        group = joint_allocation(score,seed,limits=limits,pack=True,
                                 ends=[max(score)[0]-s[-1] for b,s in seed])
        if group:
            details = dict(new_calls=[0,gap],link_votes=n)
            # A full extra rail can often be avoided in the shortest
            # polyphonic bank. Closing the residual lane early is cheaper
            # when the newly allocated track still needs three or more rows.
            bounds = [capacity(b) for b,s in group]
            if bounds[-1]>=9:
                last = len(group)-1
                taper = {last:int(max(group[-1][0])[0]*0.7)}
                slim = joint_allocation(score,group,pack=True,taper=taper)
                if slim:
                    yield slim,dict(details,closed_after=taper)
            else:
                choices = [i for i,c in enumerate(bounds[:-1]) if c>3]
                if choices:
                    j = min(choices,key=lambda i:max(group[i][0])[0])
                    bounds[j] -= 3
                    slim = joint_allocation(score,group,limits=bounds,pack=True)
                    if slim:
                        yield slim,dict(details,reduced_fan=j)
            yield group,details
            return
    # Even without another port an edited tail can extend beyond the last
    # event selected on the original rail. Explore its complete legal reach.
    full = joint_allocation(score,parts,pack=True,
                            ends=[max(score)[0]-s[-1] for b,s in parts])
    yield full or parts,dict(new_calls=[],link_votes=0)


def trim_gray_leaf(score, group):
    """Close the outer row of a two-stage Gray leaf after three quarters
    of its current wired reach. All calls and source copies remain exact.
    """
    for bank,calls in coalesce(group):
        if (isinstance(bank,BranchBank) and len(calls)>=8
                and bank.selectors[:2]==('prefix','prefix') and capacity(bank.voices[2])>3):
            j = next(i for i,(v,_) in enumerate(group) if v is bank.voices[2])
            taper = {j:3*max(group[j][0])[0]//4}
            slim = joint_allocation(score,group,pack=True,taper=taper)
            if slim:
                yield slim,taper


def deck_candidates(score, group, detail, span, cost):
    """Price folded shared inputs and a short extra rail on a Gray branch.

    The limit concerns wire capacity at an already assigned port. Candidate
    contents still come from matching all calls against the whole score.
    """
    boxes,blocks,reps,radius,volume,*_ = cost
    before = dict(boxes=boxes,blocks=blocks,volume=volume,
                  radius=radius,width=span,repeaters=reps)
    for rows,reach,shrink in ((3,12,3),(2,11,1),(2,8,4),(2,12,3)):
        yield group,dict(detail,deck_min_rows=rows,deck_before=before),(
            (False,reach,span-shrink),)
    for bank,calls in coalesce(group):
        if (not isinstance(bank,BranchBank) or len(calls)<8 or
                bank.selectors[:2]!=('prefix','prefix') or capacity(bank.voices[1])!=3):
            continue
        j = next(i for i,(v,_) in enumerate(group) if v is bank.voices[1])
        bounds = [capacity(v) for v,_ in group]
        bounds[j] += 3
        for end in (3*calls[1]//4,calls[1]):
            limit = {j:end-1}
            trial = joint_allocation(score,group,limits=bounds,taper=limit)
            if trial and sum(b.total() for b,_ in trial)<before['boxes']:
                info = dict(detail,early_fan_limit=limit,deck_min_rows=2,deck_before=before)
                yield trial,info,((True,12,span-7),(True,14,span-6),
                                  (False,16,span-2),(True,16,span-2))


def relink(parts,limits=None):
    """Keep one endpoint of a shared pair and swap its other endpoint with
    a residual copy of the same tone. Only accept fewer occupied joints.
    """
    if not parts or list(parts[-1][1])!=[0]:
        return parts
    caps = [capacity(b) for b,_ in parts]
    loads = [Counter(t for t,i,k in b.elements()) for b,_ in parts]
    arms = [(j,s[1]) for j,(_,s) in enumerate(parts) if len(s)==2 and not s[0]]
    group = [(v.copy(),s) for v,s in parts]
    rest = group[-1][0]
    for j,gap in arms:
        body = group[j][0]
        for t,i,k in sorted(body):
            for _ in range(body[t,i,k]):
                best = None
                for a,b in ((t,t+gap),(t+gap,t)):
                    for dest,span in arms:
                        for u in (a-span,a+span):
                            x = min(a,u)
                            if u==b or not rest[u,i,k] or not loads[dest][x] or not loads[-1][b]:
                                continue
                            if loads[dest][x]>=caps[dest] or loads[-1][b]>=caps[-1]:
                                continue
                            if limits and any(q in limits and y>limits[q] and loads[q][y]>=caps[q]-3
                                              for q,y in ((dest,x),(len(group)-1,b))):
                                continue
                            # Three simultaneous boxes share a conductor.
                            # Count the joints vacated minus those opened.
                            gain = (int(loads[j][t]%3==1)+int(loads[-1][u]%3==1)
                                    -int(loads[dest][x]%3==0)-int(loads[-1][b]%3==0))
                            key = (-gain,dest,x,b,u)
                            if gain>0 and (not best or key<best):
                                best = key
                if best is None:
                    break
                _,dest,x,b,u = best
                for q,y,d in ((j,t,-1),(-1,u,-1),(dest,x,1),(-1,b,1)):
                    loads[q][y] += d
                    group[q][0][y,i,k] += d
    return [(+v,s) for v,s in group] if all(+v for v,_ in group) else parts


def relink_candidates(score,group,detail,span,meta):
    limits = {**detail.get('gray_leaf_limit',{}),**detail.get('early_fan_limit',{})}
    trial = relink(group,limits)
    changes = sum((a-b).total() for (a,_),(b,_) in zip(group,trial))
    if not changes:
        return
    reach = meta['phase']['overhang']+4
    outer = meta['phase']['outer_root']
    for pad in sorted({10,12,reach}):
        info = dict(detail,relinked_boxes=changes,return_limit=pad)
        yield trial,info,[(outer,reach,span-shrink) for shrink in (1,2)]
    for j in detail.get('early_fan_limit',{}):
        # Price an extra physical fan period, including the entire return.
        calls = group[j][1]
        limit = {j:2*calls[1]-1}
        wider = joint_allocation(score,group,taper={**limits,**limit})
        if not wider or sum(v.total() for v,_ in wider)>=sum(v.total() for v,_ in group):
            continue
        trial = relink(wider,{**limits,**limit})
        changes = sum((a-b).total() for (a,_),(b,_) in zip(wider,trial))
        info = dict(detail,early_fan_limit=limit,relinked_boxes=changes,return_limit=10,
                    fan_periods=2)
        yield trial,info,[(outer,reach-2,span-2),(outer,reach,span-1)]


def compact_aligned(score,parts,detail,links):
    """Reprice the joints after the final port change, preserving fan cutoffs."""
    from .aligned_lr import _proof, used_links

    if not links or 'alignment' not in detail:
        return
    limits = {**detail.get('early_fan_limit',{}),**detail.get('gray_leaf_limit',{})}
    change = detail.get('retarget',{})
    if 'last_fork' in change:
        limits[len(parts)-1] = change['last_fork']
    before = used_links(parts,links)
    ends = [max(score)[0]-s[-1] for _,s in parts]
    # An alignment-first pass may free a joint that was occupied when the
    # previous diode price was computed. Reprice on that alternative too.
    for align_first in (False,True):
        seed = parts
        if align_first:
            seed = joint_allocation(score,parts,taper=limits,ends=ends,aligned=links,reopen='links')
            if not seed or seed==parts:
                continue
        trial = joint_allocation(score,seed,taper=limits,ends=ends,aligned=links,reopen='diodes')
        if not trial:
            continue
        packed = relink(trial,limits)
        for group in ([packed,trial] if packed!=trial else [trial]):
            if group==parts or expand(group)!=score:
                continue
            after = used_links(group,links)
            if after.total()<before.total():
                continue
            info = dict(detail,prior_alignment=detail['alignment'],
                        alignment=_proof(links,before,after),
                        compact_aligned=dict(align_first=align_first,
                            relinked=sum((a-b).total() for (a,_),(b,_) in zip(trial,group))))
            if change:
                hits = used_links(group[-2:-1],links).total()
                if not hits:
                    continue
                info['retarget'] = dict(change,matched=hits)
            yield group,info


def refine_phase(score, parts, incumbent, errors):
    from .multi_lr import _route, place
    old,_,meta = incumbent
    boxes,blocks,reps,radius,volume,_,width = old
    if not any(isinstance(b,BranchBank) for b,s in coalesce(parts)):
        return incumbent
    best = incumbent
    rank = (boxes,blocks*volume,blocks,reps,radius)
    chosen = None
    baseline = None
    def candidates():
        nonlocal baseline
        for group,detail in proposals(score,parts):
            yield group,detail,((False,6,0),(False,6,-3),(False,6,-2),
                                (True,0,1),(True,6,3),(False,10,-2))
        if chosen:
            group,detail,span = chosen
            for slim,taper in trim_gray_leaf(score,group):
                info = dict(detail,gray_leaf_limit=taper)
                if 'closed_after' in info:
                    info['seed_closed_after'] = info.pop('closed_after')
                yield slim,info,(
                    (False,10,span-width+2),(True,12,span-width+1))
        # Hold this reference fixed across deck trials. A trial with a
        # smaller footprint must not block a later one saving more boxes.
        baseline = best
        seed = chosen or (parts,dict(new_calls=[],link_votes=0),width)
        for trial,info,profiles in deck_candidates(score,*seed,baseline[0]):
            yield trial,info,[(o,r,w-width) for o,r,w in profiles]
        if chosen and 'deck_min_rows' in chosen[1]:
            baseline = best
            for trial,info,profiles in relink_candidates(score,*chosen,baseline[2]):
                yield trial,info,[(o,r,w-width) for o,r,w in profiles]
        if chosen:
            from .aligned_lr import alignment_trials, edited_links, reopen_trials, retarget_trials
            links = edited_links(score)
            baseline = best
            group,detail,span = chosen
            phase = baseline[2]['phase']
            reach,outer = phase['overhang'],phase['outer_root']
            for trial,info in alignment_trials(score,group,detail,links=links):
                yield trial,info,[(outer,reach,span-width)]
                if 'alignment' in chosen[1]:
                    break
                if 'gray_leaf_limit' in detail:
                    yield trial,info,[(outer,reach+extra,span-width+dw)
                                      for dw in (0,1) for extra in (2,3,4)]
                    if 'alignment' in chosen[1]:
                        break
            baseline = best
            group,detail,span = chosen
            phase = baseline[2]['phase']
            reach,outer = phase['overhang'],phase['outer_root']
            # Rebuild both the outgoing and returning rails. More space on
            # the return can save a complete layer in a narrower bank.
            for trial,info in reopen_trials(score,group,detail,links):
                yield trial,info,[(outer,reach+extra,span-width+dw)
                                  for dw,extra in ((0,0),(-4,6),(2,6),(-3,4),
                                                   (-2,6),(1,4),(0,6),(-1,4))]
            baseline = best
            group,detail,span = chosen
            phase = baseline[2]['phase']
            reach,outer = phase['overhang'],phase['outer_root']
            for trial,info in retarget_trials(score,group,detail,links):
                yield trial,info,[(outer,reach+extra,span-width+dw)
                                  for dw,extra in ((0,0),(0,2),(-1,2),(1,4),(-2,6))]
                if 'last_fork' in info['retarget']:
                    # A second selector starts two columns farther east.
                    # Let its high return use the same west edge as the root.
                    yield trial,dict(info,align_returns=True),[
                        (outer,reach-extra,span-width-1) for extra in (0,1)]
            baseline = best
            group,detail,span = chosen
            phase = baseline[2]['phase']
            reach,outer = phase['overhang'],phase['outer_root']
            for trial,info in compact_aligned(score,group,detail,links):
                # Narrow the music bank one column. A shared west return
                # can borrow up to one extra three-block chord pitch.
                for extra in ((0,2,3) if info.get('align_returns') else (0,)):
                    pad = detail.get('return_limit',8)+extra
                    yield trial,dict(info,return_limit=pad),[(outer,reach+1,span-width-1)]

    for group,detail,profiles in candidates():
        count = sum(b.total() for b,_ in group)
        if count>rank[0] or expand(group)!=score:
            continue
        banks = list(coalesce(group))
        if not 2<=len(banks)<=5:
            continue
        for b,s in banks:
            if isinstance(b,BranchBank):
                b.spare_slots = b.shared_pickup = True
                b.shared_deck = detail.get('deck_min_rows',0)
                b.align_returns = detail.get('align_returns',False)
                b.gray = len(s)>=8 and b.selectors[:2]==('prefix','prefix')
        # Shift the upper return over the input riser. The controller and
        # music footprints are still checked independently on both decks.
        for outer,reach,delta in profiles:
            span = width+delta
            for b,s in banks:
                if isinstance(b,BranchBank):
                    b.overhang = reach
                    b.outer_root = outer and len(b.voices)>1
            try:
                pad = detail.get('return_limit',8)
                fixed = 'alignment' in detail or ('relinked_boxes' in detail and 'fan_periods' not in detail)
                layouts = [] if fixed else _route(
                    score,banks,span,0,preview_only=True,return_limit=pad)
                if baseline and 'bank_pack_offsets' in baseline[2]:
                    ref = baseline[2]
                    offsets = ref['bank_pack_offsets']
                    if len(offsets)==len(banks) and all(tuple(item['offsets'])!=tuple(offsets) for item in layouts):
                        layouts.append(dict(kind=ref['bank_pack_kind'],offsets=offsets))
            except ValueError as exc:
                errors.append(f'phase preview {span}: {exc}')
                continue
            for layout in layouts:
                if 'fan_periods' in detail:
                    layout = dict(layout,forward=True)
                try:
                    w,m = place(score,banks,span,0,layout=layout,return_limit=pad)
                except ValueError as exc:
                    errors.append(f'phase layout {span}: {exc}')
                    continue
                size = len(w)
                if (m['radius']>=46 or m['volume']-size>volume-blocks or
                        size-count>blocks-boxes or size>blocks or m['volume']>volume):
                    continue
                repeaters = sum('repeater[' in state for state in w.values())
                key = count,size*m['volume'],size,repeaters,m['radius']
                if repeaters>reps or (key>=rank and
                        ('alignment' not in detail or key[:4]!=rank[:4])):
                    continue
                if baseline or 'gray_leaf_limit' in detail:
                    n,total,rp,_,vol,*_ = (baseline or best)[0]
                    if (size-count>total-n or size>total or m['volume']-size>vol-total
                            or repeaters>rp or m['volume']>vol or count>n):
                        continue
                if count!=len(m['sites']) or count!=sum('note_block[' in s for s in w.values()):
                    raise ValueError('shared voice sites differ from physical notes')
                gray = [j for j,r in enumerate(m['routes']) if r['bank'].get('gray_readers')]
                phase = dict(detail,overhang=reach,outer_root=outer,gray_routes=gray,
                             before=dict(boxes=boxes,blocks=blocks,repeaters=reps,
                                         radius=radius,volume=volume),
                             voices=[dict(calls=s,boxes=b.total()) for b,s in group])
                content = classify(score,group)
                if detail['new_calls']:
                    phase['new_port'] = classify(score,group[-2:-1])
                m.update(width=span,clearance_pad=0,pack_delays=True,phase=phase,
                         content=dict(content,proposal='edited alignment' if 'alignment' in detail
                                      else 'linked residual' if detail['new_calls']
                                      else 'extended ports'),
                         scheduler_kind='Gray address masks' if gray else meta['scheduler_kind'],
                         prior_content=meta['content'])
                if 'joint_allocation' in meta:
                    m['prior_joint_allocation'] = meta['joint_allocation']
                rank = key
                chosen = group,detail,span
                best = (count,size,repeaters,m['radius'],m['volume'],0,span),w,m
    return best
