"""Open one Gray inhibit line. Verify every newly audible site in both rounds."""
import argparse
import hashlib
import json
import os
from unittest.mock import patch
from collections import Counter
from pathlib import Path

from paper_lr_cut import sounds, check, save_schem, block_state, load_structure
from miaunoteblock.fractal.logic.loop_schedule import execution_groups


def expected(meta,route,bit):
    bank = meta['routes'][route]['bank']
    if len(bank['voices'])!=3 or bit not in (0,1):
        raise ValueError('need a two-bit, three-voice Gray bank')
    calls = bank['voices'][0]['calls']
    address = [v & ~(2>>bit) for v in bank['gray_codes']]
    cursor = sum(r['bank'].get('notes',sum(v['boxes'] for v in r['bank'].get('voices',[])))
                 for r in meta['routes'][:route])
    sites = {}
    for j,v in enumerate(bank['voices']):
        if 'gray_terms' in bank:
            terms = bank['gray_terms'][j]
            extra = [u for u,c in zip(calls,address)
                     if any(c&mask==value for mask,value in terms) and u not in v['calls']]
        else:
            extra = [u for u,c in zip(calls,address) if c<(4>>j) and u not in v['calls']]
        for count,offsets in execution_groups(v):
            for x,y,z,ts in meta['sites'][cursor:cursor+count]:
                assert [t-ts[0] for t in ts]==[u+k for u in v['calls'] for k in offsets]
                if extra:
                    sites[x,y,z] = [u+k for u in extra for k in offsets]
            cursor += count
    return sites


def run(path,intact,out,route,bit,origin):
    meta = json.loads(path.with_suffix('.json').read_bytes())['meta']
    sites = expected(meta,route,bit)
    pos = tuple(meta['routes'][route]['bank']['gray_readers'][bit])
    world = {p:block_state(b) for p,b in load_structure(str(path)).items()}
    assert 'mode=compare' in world.pop(pos)
    out.mkdir(parents=True,exist_ok=False)
    modified = out/path.name
    save_schem(world,str(modified))
    modified.with_suffix('.json').write_bytes(path.with_suffix('.json').read_bytes())
    # Opening a mask lets the rail ring past the source song's last note.
    # Leave a complete extra clock train between starts and after round two.
    train = meta['routes'][route]['starts']
    with patch.dict(os.environ,DENSE_PASTE_EXTRA_GT=str(2*train[-1])):
        check(modified,out,origin)
    count = sum(map(len,sites.values()))
    report = dict(source=hashlib.sha256(path.read_bytes()).hexdigest(),reader=pos,
                  bit=bit,affected_boxes=len(sites),added_per_round=count,modes={})
    for mode in ('silent','worldedit'):
        original,starts = sounds(intact,path.stem,mode,meta)
        got,actions = sounds(out,path.stem,mode,meta)
        assert starts[0]==actions[0] and actions[1]-starts[1]==2*train[-1] and count>0
        original = Counter({(t+(actions[1]-starts[1] if t>=starts[1] else 0),p,i,k):n
                            for (t,p,i,k),n in original.items()})
        starts = actions
        # The first sound of an affected site in each round has offset zero.
        origins = {}
        for t,p,i,k in sorted(original):
            if p in sites:
                origins.setdefault((p,t>=starts[1]),(t,i,k))
        assert len(origins)==2*len(sites)
        want = original+Counter((t+2*u,p,i,k) for (p,_),(t,i,k) in origins.items() for u in sites[p])
        report['modes'][mode] = dict(intact=original.total(),actual=got.total(),
            added=got.total()-original.total(),missing=(want-got).total(),extra=(got-want).total(),
            passed=want==got and got.total()==original.total()+2*count)
    print(report,flush=True)
    (out/'control.json').write_text(json.dumps(report,indent=2),encoding='utf8')
    return all(r['passed'] for r in report['modes'].values())


if __name__=='__main__':
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('path','intact','out'):
        p.add_argument(name,type=Path)
    p.add_argument('--route',type=int,default=0)
    p.add_argument('--bit',type=int,choices=(0,1),required=True)
    p.add_argument('--origin',type=int,default=48000)
    raise SystemExit(0 if run(**vars(p.parse_args())) else 1)
