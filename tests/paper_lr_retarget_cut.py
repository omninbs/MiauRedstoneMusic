"""Disconnect the second call of a retargeted LR branch and compare all events."""
import argparse
import hashlib
import json
from pathlib import Path

from paper_lr_cut import sounds, check, save_schem, block_state, load_structure


def run(path, intact, out, origin, bank=None):
    meta = json.loads(path.with_suffix('.json').read_bytes())['meta']
    if bank:
        # Last diode of the reflected return. The direct route must
        # still play every first call, including all unison copies.
        assert meta['density']['inset_launch']
        idx,gate = {'middle':(2,(1,35,12)), 'approach':(4,(9,0,18))}[bank]
        target = meta['banks'][idx]
        a,b = target['starts']
        calls = [0,b-a]
        expected = target['stats']['notes']
    else:
        phase = meta['phase']
        calls = phase['new_calls']
        assert len(calls)==2 and calls[0]==0 and phase['retarget']['matched']>0
        route, = [r for r in meta['routes'] if r['starts']==calls]
        assert route['replay']=='folded'
        x,y,z = route['entry']
        gate = x+2,y,z
        expected = route['bank']['notes']
    world = {p:block_state(b) for p,b in load_structure(str(path)).items()}
    assert 'repeater' in world[gate] and 'facing=west' in world[gate]
    del world[gate]
    sites = {(x,y,z):ts[1] for x,y,z,ts in meta['sites']
             if [t-ts[0] for t in ts]==calls}
    assert len(sites)==expected>0
    out.mkdir(parents=True)
    modified = out/path.name
    save_schem(world,str(modified))
    modified.with_suffix('.json').write_bytes(path.with_suffix('.json').read_bytes())
    check(modified,out,origin)
    report = dict(source=hashlib.sha256(path.read_bytes()).hexdigest(),gate=gate,
                  calls=calls,expected_loss_per_round=len(sites),modes={})
    for mode in ('silent','worldedit'):
        original,starts = sounds(intact,path.stem,mode,meta)
        got,actions = sounds(out,path.stem,mode,meta)
        assert actions==starts
        want = original.copy()
        for event in original:
            tick,pos,_,_ = event
            if pos in sites and tick-meta['sound_lead_gt']-2*sites[pos] in starts:
                want[event] -= 1
        assert original.total()-want.total()==2*len(sites)
        report['modes'][mode] = dict(intact=original.total(),actual=got.total(),
            missing=(want-got).total(),extra=(got-want).total(),passed=want==got)
    (out/'control.json').write_text(json.dumps(report,indent=2),encoding='utf8')
    print(report)
    return all(row['passed'] for row in report['modes'].values())


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('path','intact','out'):
        parser.add_argument(name,type=Path)
    parser.add_argument('--origin',type=int,default=198000)
    parser.add_argument('--bank',choices=('middle','approach'))
    raise SystemExit(0 if run(**vars(parser.parse_args())) else 1)
