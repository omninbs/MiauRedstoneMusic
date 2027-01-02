"""Coalesce complete linear tails on a common trigger without merging notes."""
from collections import Counter,defaultdict
from itertools import combinations
from math import dist

from .fork_sustain import _delay
from .loop import _dust
from .physical import STONE


def _owners(meta):
    # A delayed lane owns its sites in the same order as the cut audit.
    pos = 0
    owner = {}
    for i,bank in enumerate(meta.get('banks',())):
        end = pos+bank['stats']['notes']
        if bank['stats']['layout']=='compact':
            for x,y,z,ts in meta['sites'][pos:end]:
                owner[x,y,z] = i
        pos = end
    return owner


def _tails(w,sites,owner):
    banks = owner or {}
    for (x,y,z),ts in sites.items():
        for step,face in ((1,'west'),(-1,'east')):
            if (x+step,y,z) in w or not _delay(w,(x-step,y,z),face):
                continue
            head = (x,y,z)
            notes = [head]+[(x,y,z+h) for h in (-1,1) if (x,y,z+h) in w]
            if any(sites.get(p)!=ts or banks.get(p)!=banks.get(head) for p in notes):
                continue
            if owner is not None and head not in owner:
                continue
            if any((x,y+1,k) in w for _,_,k in notes):
                continue
            line = []
            at = x-step
            while _delay(w,(at,y,z),face):
                line.append((at,y,z))
                at -= step
            source = at,y,z
            delay = sum(_delay(w,p,face) for p in line)
            if source not in sites or [t+delay for t in sites[source]]!=ts:
                continue
            if any(w.get((a,y-1,z))!=STONE or (a,y+1,z) in w or
                   any((a,y,z+h) in w for h in (-1,1)) for a,_,_ in line):
                continue
            yield dict(head=head,step=step,notes=notes,line=line,bank=banks.get(head))


def _column(w,p):
    x,y,z = p
    state = w[p]
    depth = 3 if 'instrument=snare' in state else 2
    if 'instrument=harp' in state and (x,y-1,z) not in w:
        depth = 1
    return [(x,y-i,z) for i in range(depth)]


def _layout(lead,n):
    x,y,z = lead['head']
    step = lead['step']
    if n<=4:
        return {},[(x,y,z),(x,y,z-1),(x,y,z+1),(x+step,y,z)][:n]
    # The input diode strongly powers the first spine block. Dust on
    # top weakly powers successive blocks, driving both exposed flanks.
    length = n//2
    if length>15:
        return None
    add = {}
    slots = []
    for j in range(length):
        a = x+step*j
        add[a,y,z] = STONE
        add[a,y+1,z] = _dust(east='side',west='side')
        slots.extend([(a,y,z-1),(a,y,z+1)])
    if n%2:
        slots.append((x+step*length,y,z))
    return add,slots


def _merge(w,sites,tails,ear,bounds):
    notes = [p for t in tails for p in t['notes']]
    layout = _layout(tails[0],len(notes))
    if not layout or len(set(notes))!=len(notes):
        return
    add,slots = layout
    deleted = set()
    balances = Counter()
    for i,t in enumerate(tails):
        cells = {q for p in t['notes'] for q in _column(w,p)}
        # A harp can sit on a live control block. Do not relocate its circuit.
        if any('[' in w.get(q,'') and '[axis=' not in w[q] for q in cells if q not in t['notes']):
            return
        if i:
            for x,y,z in t['line']:
                cells.update(((x,y,z),(x,y-1,z)))
        if not cells<=w.keys() or cells & deleted:
            return
        deleted.update(cells)
        balances[t['bank']] -= len(cells)
    if any(dist(p,ear)>=46 for p in slots):
        return
    moves = dict(zip(notes,slots))
    for p,(x,y,z) in moves.items():
        for h,q in enumerate(_column(w,p)):
            add[x,y-h,z] = w[q]
    balances[tails[0]['bank']] += len(add)
    if len(add)>len(deleted) or any(p in w and p not in deleted for p in add):
        return
    for p in add:
        if not all(lo<=v<=hi for v,lo,hi in zip(p,bounds['min'],bounds['max'])):
            return
        x,y,z = p
        if (x,y-1,z) in sites and (x,y-1,z) not in deleted:
            return
    for p,q in moves.items():
        x,y,z = q
        for check in [(x,y+1,z)]+([(x,y-1,z)] if len(_column(w,p))==1 else []):
            if check in add or (check in w and check not in deleted):
                return
    # Leave at least one clear horizontal cell around the raised wire.
    for (x,y,z),s in add.items():
        if 'redstone_wire[' in s and any(q in w and q not in deleted for q in
                ((x+1,y,z),(x-1,y,z),(x,y,z-1),(x,y,z+1),(x,y+1,z))):
            return
    return dict(add=add,deleted=deleted,moves=moves,balances=balances,
                saved=len(deleted)-len(add),diodes=sum(len(t['line']) for t in tails[1:]),
                head=tails[0]['head'],triggers=[t['head'] for t in tails],
                owner=tails[0]['bank'],calls=sites[notes[0]])


def pack_tails(world,meta,bounds):
    previous = [i for i,b in enumerate(meta.get('banks',())) for _ in range(b['stats']['notes'])]
    owner = _owners(meta) if meta.get('banks') else None
    rows = meta['sites']
    sites = {tuple(s[:3]):s[3] for s in rows}
    groups = defaultdict(list)
    for tail in _tails(world,sites,owner):
        groups[tuple(sites[tail['head']])].append(tail)
    history = []
    for ts,group in sorted(groups.items(),reverse=True):
        if len(group)<2:
            continue
        # Do not detach a tail whose last surviving note was already moved.
        current = {t['head']:t for t in _tails(world,sites,owner)}
        group = [current[t['head']] for t in group if t['head'] in current]
        best = None
        for lead in group:
            others = sorted((t for t in group if t is not lead),
                            key=lambda t:-len(t['line']))[:7]
            for count in range(1,len(others)+1):
                for subset in combinations(others,count):
                    pick = _merge(world,sites,[lead,*subset],meta['ear'],bounds)
                    if not pick:
                        continue
                    key = pick['saved'],pick['diodes'],-len(pick['add'])
                    if best is None or key>best[0]:
                        best = key,pick
        if not best:
            continue
        _,pick = best
        for q in pick.pop('deleted'):
            del world[q]
        world.update(pick.pop('add'))
        for i,delta in pick.pop('balances').items():
            if i is not None:
                meta['banks'][i]['stats']['blocks'] += delta
        moves = pick.pop('moves')
        original = {tuple(s[:3]):s for s in rows}
        for p in moves:
            del sites[p]
        for p,q in moves.items():
            original[p][:3] = q
            sites[q] = list(ts)
            if pick['owner'] is not None:
                i = owner[p]
                meta['banks'][i]['stats']['notes'] -= 1
                meta['banks'][pick['owner']]['stats']['notes'] += 1
        if pick['owner'] is not None:
            for p in moves:
                del owner[p]
            owner.update({q:pick['owner'] for q in moves.values()})
        pick.update(moves=list(moves.items()),boxes=len(moves))
        history.append(pick)
    if owner and history:
        # Keep non-compact banks in place, including the terminal shutter.
        order = {id(row):owner.get(tuple(row[:3]),original_owner)
                 for row,original_owner in zip(rows,previous)}
        rows.sort(key=lambda row:order[id(row)])
    return history
