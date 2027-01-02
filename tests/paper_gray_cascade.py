"""Exercise three nested, nonconsecutive masks and cut their common gate."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys

import report_dense_full
from paper_gray_program import fixture, verify_readers
from paper_lr_cut import block_state, check, load_structure, save_schem, sounds


MASKS = [7,0,0,4,4,0,0,6]


def run(root,enabled):
    root.mkdir(parents=True)
    path = fixture(root,MASKS,cascade=enabled)
    meta = json.loads(path.with_suffix('.json').read_bytes())['meta']
    bank = meta['routes'][0]['bank']
    assert bank['gray_cascades']==([[2,0,1,0],[1,0,0,0]] if enabled else [])
    assert len(bank['gray_readers'])==(3 if enabled else 6)
    check(path,root,176000+enabled*5000)
    report_dense_full.OUT = root
    row = report_dense_full.audit(path)
    assert row['passed'] and row['radius_at_ear']<46
    verify_readers(path,root,row,meta)
    (root/'summary.json').write_text(json.dumps(row,indent=2),encoding='utf8')


def cut(root,out):
    path = root/'mask8_denseLR.schem'
    meta = json.loads(path.with_suffix('.json').read_bytes())['meta']
    bank = meta['routes'][0]['bank']
    assert meta['expected_masks']==MASKS and bank['gray_literals'][0]==[2,0,0,0]
    x,y,z = bank['gray_readers'][0]
    position = x+1,y,z
    w = {p:block_state(b) for p,b in load_structure(str(path)).items()}
    assert 'repeater' in w.pop(position)
    out.mkdir(parents=True)
    target = out/path.name
    save_schem(w,str(target))
    target.with_suffix('.json').write_bytes(path.with_suffix('.json').read_bytes())
    check(target,out,186000)
    report = dict(source=sha256(path.read_bytes()).hexdigest(),removed=position,modes={})
    # With the low bit unconstrained, each original call also activates
    # its neighbour across the low Gray edge. All three outputs must change.
    expected = [7,7,4,4,4,4,6,6]
    for mode in ('silent','worldedit'):
        original,starts = sounds(root,path.stem,mode,meta)
        got,actions = sounds(out,path.stem,mode,meta)
        assert actions==starts and original.total()==14
        target_events = Counter()
        for launch in starts:
            first = launch+meta['sound_lead_gt']
            attack = {e[3]+33:e for e in original if e[0]==first}
            assert set(attack)=={40,41,42}
            for j,mask in enumerate(expected):
                for lane in range(3):
                    if mask>>lane&1:
                        target_events[first+128*j,*attack[40+lane][1:]] += 1
        assert got==target_events
        report['modes'][mode] = dict(passed=True,intact=original.total(),cut=got.total(),
                                     expected_masks=expected,rounds=2)
    (out/'control.json').write_text(json.dumps(report,indent=2),encoding='utf8')


if __name__=='__main__':
    if '--cut' in sys.argv:
        cut(Path(sys.argv[1]),Path(sys.argv[2]))
    else:
        run(Path(sys.argv[1]),'--cascade' in sys.argv)
