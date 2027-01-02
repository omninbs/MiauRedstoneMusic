"""Disconnect the transverse diode of a mirrored long-score Compact fork."""
from collections import Counter
from pathlib import Path
import hashlib
import json
import sys

from paper_lr_cut import sounds, check, save_schem, block_state, load_structure


def targets(meta):
    center = meta['lever'][2]
    offset = 0
    for bank in meta['banks']:
        stats = bank['stats']
        end = offset+stats['notes']
        if 'fork_tick' in stats:
            sites = meta['sites'][offset:end]
            tick = stats['fork_tick']
            assert bank['starts']==[0] and len(sites)==stats['notes']
            x,y,z = next((x,y,z) for x,y,z,ts in sites if ts==[tick] and z==center+2)
            muted = {(u,h,v) for u,h,v,ts in sites if v<center}
            assert muted and all(ts[0]>tick for u,h,v,ts in sites if v<center)
            return (x,y,z-1),muted
        offset = end
    raise ValueError('no delayed Compact fork')


def run(path,intact,out,origin):
    meta = json.loads(path.with_suffix('.json').read_bytes())['meta']
    gate,muted = targets(meta)
    return disconnect(path,intact,out,origin,meta,gate,muted,len(muted),'south')


def disconnect(path,intact,out,origin,meta,gate,muted,lost,facing):
    w = {p:block_state(b) for p,b in load_structure(str(path)).items()}
    state = w.pop(gate)
    assert 'repeater[' in state and 'facing='+facing in state
    out.mkdir(parents=True,exist_ok=False)
    modified = out/path.name
    save_schem(w,str(modified))
    modified.with_suffix('.json').write_bytes(path.with_suffix('.json').read_bytes())
    check(modified,out,origin)
    result = dict(source=hashlib.sha256(path.read_bytes()).hexdigest(),cut=gate,
                  muted_boxes=len(muted),loss_per_round=lost,modes={})
    for mode in ('silent','worldedit'):
        original,starts = sounds(intact,path.stem,mode,meta)
        got,actions = sounds(out,path.stem,mode,meta)
        assert actions==starts
        want = Counter({k:v for k,v in original.items() if k[1] not in muted})
        assert original.total()-want.total()==2*lost
        result['modes'][mode] = dict(intact=original.total(),actual=got.total(),
            missing=(want-got).total(),extra=(got-want).total(),passed=want==got)
    (out/'control.json').write_text(json.dumps(result,indent=2),encoding='utf8')
    print(result,flush=True)
    return all(r['passed'] for r in result['modes'].values())


if __name__=='__main__':
    raise SystemExit(0 if run(*(Path(v) for v in sys.argv[1:4]),int(sys.argv[4])) else 1)
