"""Build a competing sustain layout on a previously audited Gray tree."""
import argparse
from collections import Counter,defaultdict
from hashlib import sha256
import json
from math import dist
from pathlib import Path

from paper_lr_cut import block_state,save_schem,load_structure
from report_dense_full import INSTR
from miaunoteblock.fractal.logic.fork_sustain import candidates,recenter
from miaunoteblock.fractal.logic.loop_schedule import loops,event_count
from miaunoteblock.fractal.logic.shared_delay import share_wait
from miaunoteblock.fractal.render import world_bounds


def tones(raw):
    return {p:(INSTR.index(b['props']['instrument']),int(b['props']['note'])+33)
            for p,b in raw.items() if b['id']=='note_block'}


def score(by,sites):
    if set(by)!={tuple(r[:3]) for r in sites} or len(sites)!=len(by):
        raise ValueError('physical site mismatch')
    return Counter((t,by[x,y,z]) for x,y,z,ts in sites for t in ts)


def choose(world,meta,by):
    root = meta['routes'][0]['bank']
    if not root.get('gray_readers') or not meta.get('phase'):
        raise ValueError('requires an audited Gray tree with phase records')
    first = 0
    best = None
    comparisons = []
    for i,v in enumerate(root['voices']):
        last = first+v['boxes']
        chunk = meta['sites'][first:last]
        for c in candidates(world,chunk,v['calls'],by,meta['ear']):
            if any(not all(a<=u<=b for a,u,b in zip(meta['min'],p,meta['max'])) for p in c['add']):
                continue
            trial = world.copy()
            for p in c['delete']:
                del trial[p]
            trial.update(c['add'])
            rows = [s.copy() for s in chunk if tuple(s[:3]) not in c['remove_sites']]
            moves = recenter(trial,rows,by,c['tap'][1],meta['ear'])
            rows.extend(c['new_sites'])
            delta = len(world)-len(trial)
            stats = dict(voice=i,moves=moves,net_saved=delta,**{k:c[k] for k in
                ('tap','starts','length','tones','saved_boxes','saved_blocks','repeaters')})
            comparisons.append(stats)
            key = c['saved_boxes'],delta,-c['repeaters']
            if delta>0 and (best is None or key>best[0]):
                best = key,trial,rows,stats,first,last
        first = last
    if best is None:
        raise ValueError('no profitable fork layout')
    _,trial,rows,stats,first,last = best
    j = stats['voice']
    v = root['voices'][j]
    before = event_count(v)
    starts = stats['starts']
    n = 2*len(stats['tones'])
    v['loops'] = loops(v)+[dict(boxes=n,length=stats['length'],
                                offsets=[u-starts[0] for u in starts],tap=stats['tap'])]
    v.pop('loop_sites',None)
    v.pop('loop_strikes',None)
    v['boxes'] = len(rows)
    v['blocks'] -= stats['net_saved']
    if event_count(v)!=before:
        raise ValueError('changed voice count')
    phase = meta['phase']['voices']
    if phase[j]['calls']!=v['calls']:
        raise ValueError('wrong phase group')
    phase[j]['boxes'] -= stats['saved_boxes']+n
    phase.extend(dict(calls=[t-ts[0] for t in ts],boxes=1) for *_,ts in rows[-n:])
    meta['sites'][first:last] = rows
    return trial,stats,comparisons


def build(source,summary,out):
    data = json.loads(source.with_suffix('.json').read_bytes())
    row = json.loads(summary.read_bytes())[source.stem]
    digest = sha256(source.read_bytes()).hexdigest()
    if not row['passed'] or row['sha256']!=digest:
        raise ValueError('unverified baseline')
    if sha256(Path(data['song']).read_bytes()).hexdigest()!=data['source_sha256']:
        raise ValueError('changed NBS')
    meta = data['meta']
    raw = load_structure(str(source))
    world = {p:block_state(b) for p,b in raw.items()}
    by = tones(raw)
    sites = meta['sites']
    expected = score(by,sites)
    trial,stats,comparisons = choose(world,meta,by)
    data['shared_wait'] = share_wait(trial,meta)
    repeaters = sum('repeater[' in s for s in trial.values())
    if (len(trial)-len(sites)>len(world)-len(by) or
            repeaters>data['repeaters'] or len(sites)>=len(by)):
        raise ValueError('retain the baseline under the material limits')
    radius = max(dist(meta['ear'],s[:3]) for s in sites)
    if radius>=46 or list(world_bounds(trial)['size'])!=data['size']:
        raise ValueError('changed envelope or unsafe radius')
    chords = defaultdict(Counter)
    for (t,tone),n in expected.items():
        chords[t][tone] = n
    singles = sum(len(ts)==1 for *_,ts in sites)
    partial = sum(any(chords[t]!=chords[ts[0]] for t in ts) for *_,ts in sites)
    meta['content'].update(single_boxes=singles,partial_chord_boxes=partial,
                           equal_chord_boxes=len(sites)-partial-singles)
    meta.update(radius=radius,blocks=len(trial),shared_events=sum(len(ts) for *_,ts in sites if len(ts)>1))
    data.update(blocks=len(trial),note_blocks=len(sites),repeaters=repeaters,
                fork_sustain=dict(baseline_sha256=digest,choices=comparisons,**stats))
    target = out/source.name
    out.mkdir(parents=True,exist_ok=True)
    if target.exists() or target.with_suffix('.json').exists():
        raise FileExistsError(target)
    save_schem(trial,str(target))
    if score(tones(load_structure(str(target))),sites)!=expected:
        raise ValueError('changed attacks')
    target.with_suffix('.json').write_text(json.dumps(data,ensure_ascii=False),encoding='utf8')
    print(stats)
    return target


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('source','summary','out'):
        parser.add_argument(name,type=Path)
    print(build(**vars(parser.parse_args())))
