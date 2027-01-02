"""Lower edited ordinal correspondences to real, capacity-limited voices."""
from collections import Counter, defaultdict

from .content_lr import ContentIndex, _align_chains
from .joint_lr import capacity, expand, joint_allocation


def edited_links(score, jobs=8):
    """Union copy IDs across full-score and per-instrument alignments."""
    streams = defaultdict(Counter)
    for event,n in score.items():
        streams[event[1]][event] = n
    links = Counter()
    for stream in (score,*streams.values()):
        index = ContentIndex(stream)
        anchors = defaultdict(list)
        for j,chord in enumerate(index.tokens):
            anchors[chord].append(j)
        ranked = sorted((a for a in anchors.values() if len(a)>1),
                        key=lambda a:-len(a)*sum(n for _,n in index.tokens[a[0]]))
        for hits in ranked[:jobs]:
            for edited,paths,_ in _align_chains(index,hits):
                if edited:
                    for (_,tone,copy),path in paths.items():
                        # Restore absolute time only after matching ordinal copies.
                        a,b = path[-2:]
                        edge = index.ticks[a],index.ticks[b],*tone
                        links[edge] = max(links[edge],copy+1)
    return links


def connected_changes(parts, trial):
    """Every change touching one source event must move as a unit."""
    events = defaultdict(set)
    changes = {}
    for j,((body,calls),(new,_)) in enumerate(zip(parts,trial)):
        for t,i,k in (body-new)+(new-body):
            item = j,t,i,k
            changes[item] = new[t,i,k]-body[t,i,k]
            for u in calls:
                events[t+u,i,k].add(item)
    while changes:
        pending = {next(iter(changes))}
        component = []
        while pending:
            item = pending.pop()
            if item not in changes:
                continue
            j,t,i,k = item
            component.append((*item,changes.pop(item)))
            for u in parts[j][1]:
                pending.update(events[t+u,i,k])
        yield component


def used_links(group, links):
    used = Counter()
    for body,calls in group:
        for a,b in zip(calls,calls[1:]):
            for (t,i,k),n in body.items():
                edge = t+a,t+b,i,k
                if edge in links:
                    used[edge] += n
    return used & links


def alignment_trials(score, parts, detail, *, links=None):
    links = edited_links(score) if links is None else links
    if not links:
        return
    limits = {**detail.get('gray_leaf_limit',{}),**detail.get('early_fan_limit',{})}
    trial = joint_allocation(score,parts,taper=limits,aligned=links)
    if not trial or trial==parts:
        return
    before = used_links(parts,links)
    caps = [capacity(b) for b,_ in parts]
    # The full reassignment may be electrically valid but open an expensive
    # final row. Undo one independent exchange at a time and re-price.
    def variants():
        yield trial
        for index,component in enumerate(connected_changes(parts,trial)):
            if index>=32:
                break
            group = [(b.copy(),s) for b,s in trial]
            for j,t,i,k,d in component:
                group[j][0][t,i,k] -= d
            yield [(+b,s) for b,s in group]

    for group in variants():
        if any(not b or capacity(b)>caps[j] for j,(b,_) in enumerate(group)):
            continue
        if any(any(t>end and n>caps[j]-3 for t,n in
                   Counter(t for t,i,k in group[j][0].elements()).items())
               for j,end in limits.items()):
            continue
        after = used_links(group,links)
        if after.total()<=before.total() or expand(group)!=score:
            continue
        yield group,dict(detail,alignment=_proof(links,before,after))


def _proof(links,before,after):
    return dict(candidates=links.total(),before=before.total(),after=after.total(),
                added=[(*edge,n) for edge,n in sorted((after-before).items())],
                removed=[(*edge,n) for edge,n in sorted((before-after).items())])


def reopen_trials(score,parts,detail,links):
    """Let an existing voice acquire a new joint, including past its old end."""
    if not links:
        return
    limits = {**detail.get('gray_leaf_limit',{}),**detail.get('early_fan_limit',{})}
    before = used_links(parts,links)
    count = sum(b.total() for b,_ in parts)
    for mode in ('links','diodes'):
        ends = [max(score)[0]-s[-1] for _,s in parts] if mode=='diodes' else None
        trial = joint_allocation(score,parts,taper=limits,aligned=links,ends=ends,reopen=mode)
        if not trial or trial==parts or sum(b.total() for b,_ in trial)>count:
            continue
        after = used_links(trial,links)
        if after.total()<before.total():
            continue
        yield trial,dict(detail,prior_alignment=detail.get('alignment'),
                         alignment=_proof(links,before,after),reopen=mode)


def retarget_trials(score,parts,detail,links):
    """Rewire an existing two-call port from aligned copies in the residue.

    The residue only seeds a different invocation pattern. All voices,
    including the old pair, compete again for the complete source multiset.
    """
    if (len(parts)<2 or list(parts[-1][1])!=[0] or
            len(parts[-2][1])!=2 or list(parts[-2][1])!=detail.get('new_calls')):
        return
    rest = parts[-1][0]
    votes = Counter()
    occupied = {s[1] for _,s in parts if len(s)==2}
    for (a,b,i,k),n in links.items():
        copies = min(n,rest[a,i,k],rest[b,i,k])
        # The folded bypass needs enough time to return low before retrigger.
        if copies and b-a>=9 and b-a not in occupied:
            votes[b-a] += copies
    if not votes:
        return
    limits = [capacity(v) for v,_ in parts]
    taper = {**detail.get('gray_leaf_limit',{}),**detail.get('early_fan_limit',{})}
    count = sum(b.total() for b,_ in parts)
    before = used_links(parts,links)
    for gap,n in votes.most_common(3):
        calls = [0,gap]
        seed = parts[:-2]+[(rest,calls),parts[-1]]
        ends = [max(score)[0]-s[-1] for _,s in seed]
        group = joint_allocation(score,seed,limits=limits,taper=taper,ends=ends,
                                 aligned=links,reopen='diodes')
        if not group or sum(b.total() for b,_ in group)>=count:
            continue
        matches = used_links(group[-2:-1],links)
        if not matches:
            continue
        info = dict(detail,new_calls=calls,link_votes=n,retarget=dict(
            old_calls=list(parts[-2][1]),matched=matches.total(),before_boxes=count),
            prior_alignment=detail.get('alignment'),
            alignment=_proof(links,before,used_links(group,links)))
        yield group,info
        # A newly selected gap can extend an expensive third rail just
        # for one late chord. Reprice with its original last fork.
        if limits[-1]>=9:
            def last_fork(body):
                loads = Counter(t for t,i,k in body.elements())
                return max((t for t,n in loads.items() if n>limits[-1]-3),default=-1)
            cut = last_fork(rest)
            if last_fork(group[-1][0])<=cut:
                continue
            short = joint_allocation(score,seed,limits=limits,ends=ends,aligned=links,
                                     taper={**taper,len(parts)-1:cut},reopen='diodes')
            if not short or sum(b.total() for b,_ in short)>=count:
                continue
            hits = used_links(short[-2:-1],links).total()
            if hits:
                yield short,dict(info,retarget=dict(info['retarget'],matched=hits,last_fork=cut),
                                 alignment=_proof(links,before,used_links(short,links)))
