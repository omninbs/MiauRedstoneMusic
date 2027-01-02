"""Remove only the second trigger from a newly linked residual rail."""
from collections import Counter
from pathlib import Path
import hashlib
import json
import sys

from paper_lr_cut import sounds, check, save_schem, block_state, load_structure


def run(path,intact,out,origin):
    meta = json.loads(path.with_suffix('.json').read_bytes())['meta']
    calls = meta['phase']['new_calls']
    assert len(calls)==2
    route, = [r for r in meta['routes'] if r['starts']==calls and r['replay']=='folded']
    x,y,z = route['entry']
    pos = x+2,y,z
    w = {p:block_state(b) for p,b in load_structure(str(path)).items()}
    assert 'repeater[' in w.pop(pos)
    out.mkdir(parents=True,exist_ok=False)
    modified = out/path.name
    save_schem(w,str(modified))
    modified.with_suffix('.json').write_bytes(path.with_suffix('.json').read_bytes())
    check(modified,out,origin)
    sites = {(x,y,z):ts[1] for x,y,z,ts in meta['sites']
             if len(ts)==2 and ts[1]-ts[0]==calls[1]}
    assert len(sites)==route['bank']['notes']
    result = dict(source=hashlib.sha256(path.read_bytes()).hexdigest(),cut=pos,calls=calls,
                  loss_per_round=len(sites),modes={})
    for mode in ('silent','worldedit'):
        original,starts = sounds(intact,path.stem,mode,meta)
        got,actions = sounds(out,path.stem,mode,meta)
        assert actions==starts
        muted = {(p,start+meta['sound_lead_gt']+2*t) for p,t in sites.items() for start in starts}
        want = Counter({k:v for k,v in original.items() if (k[1],k[0]) not in muted})
        assert original.total()-want.total()==2*len(sites)
        result['modes'][mode] = dict(intact=original.total(),actual=got.total(),
            missing=(want-got).total(),extra=(got-want).total(),passed=want==got)
    print(result,flush=True)
    (out/'control.json').write_text(json.dumps(result,indent=2),encoding='utf8')
    return all(r['passed'] for r in result['modes'].values())


if __name__=='__main__':
    raise SystemExit(0 if run(*(Path(v) for v in sys.argv[1:4]),int(sys.argv[4])) else 1)
