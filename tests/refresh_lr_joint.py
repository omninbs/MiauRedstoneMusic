"""Joint physical search on an audited score. Each new export needs Paper replay."""
import argparse
from collections import Counter,defaultdict
from hashlib import sha256
import json
from math import dist
from pathlib import Path
import shutil

from refresh_lr_fork import tones,score,block_state,load_structure,save_schem
from miaunoteblock.fractal.logic.edge_fold import compact
from miaunoteblock.fractal.logic.joint_layout import search,apply_plan,describe
from miaunoteblock.fractal.render import world_bounds


def build(source,summary,out,rank=0,width=64):
    data = json.loads(source.with_suffix('.json').read_bytes())
    record = json.loads(summary.read_bytes())[source.stem]
    digest = sha256(source.read_bytes()).hexdigest()
    if not record['passed'] or record['sha256']!=digest:
        raise ValueError('unverified baseline')
    if sha256(Path(data['song']).read_bytes()).hexdigest()!=data['source_sha256']:
        raise ValueError('changed score')
    raw = load_structure(str(source))
    world = {p:block_state(b) for p,b in raw.items()}
    by = tones(raw)
    meta = data['meta']
    expected = score(by,meta['sites'])
    ops,plans = search(world,meta,by,width)
    if not 0<=rank<len(plans):
        raise ValueError('no such plan')
    plan = plans[rank]
    trial,meta = apply_plan(world,meta,ops,plan)
    folds = compact(trial)
    bounds = world_bounds(trial)
    sites = meta['sites']
    count = sum('repeater[' in s for s in trial.values())
    radius = max(dist(meta['ear'],s[:3]) for s in sites)
    if (radius>=46 or len(trial)-len(sites)>len(world)-len(by) or len(sites)>len(by)
            or count>data['repeaters'] or any(a>b for a,b in zip(bounds['size'],data['size']))):
        raise ValueError('layout exceeds limits')
    out.mkdir(parents=True,exist_ok=True)
    target = out/source.name
    if target.exists() or target.with_suffix('.json').exists():
        raise FileExistsError(target)
    report = dict(baseline=digest,width=width,rank=rank,choices=[describe(o) for o in ops],
                  plans=plans,selected=plan[3],edge_fold=folds)
    if trial==world:
        shutil.copy2(source,target)
        shutil.copy2(source.with_suffix('.json'),target.with_suffix('.json'))
    else:
        if plan[0]:
            chords = defaultdict(Counter)
            for (t,tone),n in expected.items():
                chords[t][tone] = n
            singles = sum(len(ts)==1 for *_,ts in sites)
            partial = sum(any(chords[t]!=chords[ts[0]] for t in ts) for *_,ts in sites)
            meta['content'].update(single_boxes=singles,partial_chord_boxes=partial,
                                   equal_chord_boxes=len(sites)-partial-singles)
            meta['shared_events'] = sum(len(ts) for *_,ts in sites if len(ts)>1)
        meta.update(bounds,radius=radius)
        data.update(meta=meta,note_blocks=len(sites),repeaters=count,
                    **{k:bounds[k] for k in ('size','blocks','volume')})
        if folds:
            data['edge_fold'] = folds
        if plan[3]:
            data['joint_edits'] = [describe(ops[i]) for i in plan[3]]
        save_schem(trial,str(target))
        if score(tones(load_structure(str(target))),sites)!=expected:
            raise ValueError('changed attacks')
        target.with_suffix('.json').write_text(json.dumps(data,ensure_ascii=False),encoding='utf8')
    target.with_suffix('.search.json').write_text(json.dumps(report,indent=2),encoding='utf8')
    print(source.stem,len(ops),plan,bounds)
    return target


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('source','summary','out'):
        parser.add_argument(name,type=Path)
    parser.add_argument('--rank',type=int,default=0)
    parser.add_argument('--width',type=int,default=64)
    print(build(**vars(parser.parse_args())))
