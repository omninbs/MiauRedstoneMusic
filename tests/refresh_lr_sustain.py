"""Compare physical sustain placements on a verified Gray tree."""
import argparse
from collections import Counter,defaultdict
import json
from hashlib import sha256
from pathlib import Path
from paper_lr_cut import block_state,save_schem,load_structure
from report_dense_full import INSTR
from miaunoteblock.fractal.logic.sustain_reuse import proposals


def lower(world,meta,index,first,voice,choice):
    """Apply one already placed alternative and retain the original Gray selector."""
    sites = meta['sites']
    last = first+voice['boxes']
    remaining = []
    for x,y,z,times in sites[first:last]:
        p = x,y,z
        if p not in choice['remove_sites']:
            q = choice['moved'] if p==choice['tap'] else p
            remaining.append([*q,times])
    new = choice['new_sites']
    sites[first:last] = remaining+new
    for p in choice['delete']:
        del world[p]
    world.update(choice['add'])
    voice['boxes'] = len(remaining)+len(new)
    voice['blocks'] -= choice['saved_blocks']
    voice['loop_sites'] = len(new)
    voice['loop_strikes'] = choice['length']
    phase = meta['phase']['voices']
    assert phase[index]['calls']==voice['calls']
    phase[index]['boxes'] = len(remaining)
    for *_,times in new:
        phase.append(dict(calls=[t-times[0] for t in times],boxes=1))
    meta['blocks'] = len(world)


def build(source,summary,out):
    info = json.loads(source.with_suffix('.json').read_bytes())
    row = json.loads(summary.read_bytes())[source.stem]
    digest = sha256(source.read_bytes()).hexdigest()
    if not row['passed'] or row['sha256']!=digest:
        raise ValueError('unverified layout')
    if sha256(Path(info['song']).read_bytes()).hexdigest()!=info['source_sha256']:
        raise ValueError('source score changed')
    blocks = load_structure(str(source))
    world = {p:block_state(b) for p,b in blocks.items()}
    meta = info['meta']
    sites = meta['sites']
    def tones(data):
        return {p:(INSTR.index(b['props']['instrument']),int(b['props']['note'])+33)
                for p,b in data.items() if b['id']=='note_block'}
    def score(mapping):
        return Counter((t,mapping[x,y,z]) for x,y,z,times in sites for t in times)
    by = tones(blocks)
    expected = score(by)
    candidates = []
    comparisons = []
    first = 0
    bank = meta['routes'][0]['bank']
    if not bank.get('gray_readers') or not meta.get('phase'):
        raise ValueError('expected a Gray tree with recorded phase groups')
    for i,voice in enumerate(bank['voices']):
        end = first+voice['boxes']
        for option in proposals(world,sites[first:end],voice['calls'],by,meta['ear'],include_costly=True):
            if all(all(a<=b<=c for a,b,c in zip(meta['min'],p,meta['max'])) for p in option['add']):
                comparisons.append(dict(voice=i,**{k:option[k] for k in (
                    'start','length','tones','tap','moved','saved_blocks','saved_boxes','repeaters')}))
                if option['saved_blocks']>0:
                    candidates.append((i,first,voice,option))
        first = end
    if not candidates:
        raise ValueError('no material savings')
    index,first,voice,choice = max(candidates,key=lambda e:(
        e[-1]['saved_boxes'],e[-1]['saved_blocks'],-e[-1]['repeaters']))
    lower(world,meta,index,first,voice,choice)
    chords = defaultdict(Counter)
    for (t,tone),n in expected.items():
        chords[t][tone] = n
    singles = sum(len(ts)==1 for *_,ts in sites)
    partial = sum(any(chords[t]!=chords[ts[0]] for t in ts) for *_,ts in sites)
    meta['content'].update(single_boxes=singles,partial_chord_boxes=partial,
                           equal_chord_boxes=len(sites)-partial-singles)
    info.update(blocks=len(world),note_blocks=len(sites),repeaters=sum('repeater[' in s for s in world.values()))
    info['sustain'] = dict(baseline_sha256=digest,placements=len(candidates),voice=index,
        **{k:choice[k] for k in ('start','length','tap','moved','saved_blocks','saved_boxes','repeaters')})
    out.mkdir(parents=True,exist_ok=True)
    target = out/source.name
    if target.exists() or target.with_suffix('.json').exists():
        raise FileExistsError(target)
    save_schem(world,str(target))
    actual = tones(load_structure(str(target)))
    if score(actual)!=expected or len(actual)!=len(sites):
        raise ValueError('changed score')
    target.with_suffix('.json').write_text(json.dumps(info,ensure_ascii=False),encoding='utf8')
    target.with_suffix('.placements.json').write_text(json.dumps(comparisons,indent=2),encoding='utf8')
    print(info['sustain'])
    return target


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('source','summary','out'):
        parser.add_argument(name,type=Path)
    print(build(**vars(parser.parse_args())))
