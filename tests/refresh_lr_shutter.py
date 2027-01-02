"""Rebuild a terminal two-call LR fork from an audited export."""
import argparse
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path

from paper_lr_cut import load_structure,block_state,save_schem
from report_dense_full import INSTR
from miaunoteblock.fractal.logic.shutter import optimize_tail


def build(source,summary,out):
    data = json.loads(source.with_suffix('.json').read_bytes())
    row = json.loads(summary.read_bytes())[source.stem]
    digest = sha256(source.read_bytes()).hexdigest()
    if not row['passed'] or row['sha256']!=digest or sha256(Path(data['song']).read_bytes()).hexdigest()!=data['source_sha256']:
        raise ValueError('baseline or source has changed')
    meta = data['meta']
    branch = meta['banks'][-1]
    stats = branch['stats']
    if stats['layout']!='LR alternating' or len(branch['starts'])!=2 or 'shutter' in meta:
        raise ValueError('need a terminal two-pass LR fork')
    raw = load_structure(str(source))
    world = {p:block_state(b) for p,b in raw.items()}
    def score(blocks,sites):
        return Counter((t,(INSTR.index(s['instrument']),int(s['note'])+33))
                       for x,y,z,times in sites for s in [blocks[x,y,z]['props']] for t in times)
    original = score(raw,meta['sites'])
    if not optimize_tail(world,meta):
        raise ValueError('keep the electronic fork')
    meta['shutter']['baseline'] = digest
    data['blocks'] = len(world)
    print(meta['shutter'])
    data['repeaters'] = sum('repeater[' in s for s in world.values())
    if list(meta['size'])!=data['size']:
        raise ValueError('envelope changed')
    out.mkdir(parents=True,exist_ok=False)
    path = out/source.name
    save_schem(world,str(path))
    if score(load_structure(str(path)),meta['sites'])!=original:
        raise ValueError('score changed')
    path.with_suffix('.json').write_text(json.dumps(data,ensure_ascii=False),encoding='utf8')
    return path


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('source','summary','out'):
        parser.add_argument(name,type=Path)
    print(build(**vars(parser.parse_args())))
