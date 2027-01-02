"""Remove the piston heads' actuators. Only declared silent strikes may appear."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from paper_lr_cut import sounds, check, save_schem, block_state, load_structure
from simulators.paper_verify.oracle import PAPER_INSTRUMENT_IDS
from report_dense_full import INSTR


def run(path,intact,out,origin):
    meta = json.loads(path.with_suffix('.json').read_bytes())['meta']
    raw = load_structure(str(path))
    world = {p:block_state(b) for p,b in raw.items()}
    if 'shutter' in meta:
        control = meta['shutter']
    else:
        control, = [r['bank'] for r in meta['routes'] if r['bank']['layout']=='gray_shutter']
    assert all(n==1 for n in control['reach'])
    for p in control['pistons']:
        state = world.pop(tuple(p))
        assert state.startswith('minecraft:piston[')
    out.mkdir(parents=True,exist_ok=False)
    target = out/path.name
    save_schem(world,str(target))
    target.with_suffix('.json').write_bytes(path.with_suffix('.json').read_bytes())
    check(target,out,origin)
    report = dict(source=sha256(path.read_bytes()).hexdigest(),removed=control['pistons'],
                  added_per_round=sum(len(s[3]) for s in control['muted']),modes={})
    for mode in ('silent','worldedit'):
        original,starts = sounds(intact,path.stem,mode,meta)
        got,actions = sounds(out,path.stem,mode,meta)
        assert actions==starts
        def normalized(events):
            return Counter({(t,p,PAPER_INSTRUMENT_IDS[i],k):n for (t,p,i,k),n in events.items()})
        extra = Counter()
        for x,y,z,times in control['muted']:
            props = raw[x,y,z]['props']
            for launch in starts:
                for t in times:
                    extra[launch+meta['sound_lead_gt']+2*t,(x,y,z),
                          INSTR.index(props['instrument']),int(props['note'])] += 1
        want = normalized(original)+extra
        actual = normalized(got)
        def power(root):
            trace = json.loads((root/path.stem/mode/'trace.json').read_bytes())
            delta = [a-b for a,b in zip(trace['lever_actions'][0]['pos'],meta['lever'])]
            return Counter((e['tick'],tuple(a-b for a,b in zip(e['pos'],delta)),
                            e['instrument'],e['note']) for e in trace['notes'])
        same = power(intact)==power(out)
        report['modes'][mode] = dict(intact=original.total(),actual=actual.total(),
            added=actual.total()-original.total(),same_power=same,missing=(want-actual).total(),
            extra=(actual-want).total(),passed=actual==want and same)
    (out/'control.json').write_text(json.dumps(report,indent=2),encoding='utf8')
    print(report)
    return all(v['passed'] for v in report['modes'].values())


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('path','intact','out'):
        parser.add_argument(name,type=Path)
    parser.add_argument('--origin',type=int,default=59000)
    raise SystemExit(0 if run(**vars(parser.parse_args())) else 1)
