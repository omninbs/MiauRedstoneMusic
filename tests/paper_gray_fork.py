"""Validate two incomparable conditions, then open one common inhibit line."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys

import report_dense_full
from paper_gray_program import fixture, verify_readers
from paper_lr_cut import block_state, check, load_structure, save_schem, sounds


def masks(n, broken=False):
    # Independent truth tables expressed in the actual Gray address bits.
    terms = {8: ((3,0),(5,0)), 16: ((7,2),(11,10)), 32: ((5,0),(9,0),(0,0))}[n]
    values = []
    for j in range(n):
        g = j^(j>>1)
        if broken:
            g &= ~1
        values.append(sum(1<<i for i,(mask,value) in enumerate(terms) if g&mask==value))
    return values


def automatic(root,enabled,direct_only):
    from contextlib import ExitStack
    from unittest.mock import patch
    from paper_aligned_gray import source
    from build_lr_acceptance import build
    from miaunoteblock.fractal.logic import aligned_gray
    from miaunoteblock.fractal.logic.gray_program import GrayProgram

    path = root/'branches.nbs'
    source(path,fork=True)
    candidates = aligned_gray.clock_candidates
    with ExitStack() as stack:
        if not enabled:
            stack.enter_context(patch.object(GrayProgram,'fork',lambda self:None))
        if direct_only:
            def direct(links,last):
                return (item for item in candidates(links,last) if item[1])
            stack.enter_context(patch.object(aligned_gray,'clock_candidates',direct))
        assert build(path,root)
    return root/'branches_denseLR.schem'


def run(root,n,enabled,direct_only=False):
    root.mkdir(parents=True)
    path = automatic(root,enabled,direct_only) if n==32 else fixture(root,masks(n),fork=enabled)
    meta = json.loads(path.with_suffix('.json').read_bytes())['meta']
    if not direct_only:
        bank = meta['routes'][0]['bank']
        assert bool(bank['gray_fork'])==enabled
        if n==32:
            assert meta['gray_alignment']['votes']==0 and meta['gray_alignment']['spanning_votes']>0
    check(path,root,230000+1000*n+5000*enabled)
    report_dense_full.OUT = root
    row = report_dense_full.audit(path)
    assert row['passed'] and row['radius_at_ear']<46
    if not direct_only:
        verify_readers(path,root,row,meta)
    (root/'summary.json').write_text(json.dumps(row,indent=2),encoding='utf8')


def cut(root,out):
    path, = root.glob('*.schem')
    meta = json.loads(path.with_suffix('.json').read_bytes())['meta']
    bank = meta['routes'][0]['bank']
    n = bank['clock_cycles']
    assert bank['gray_fork'][2]&1
    if n==32:
        assert meta['gray_alignment']['period']==64
        assert [v['boxes'] for v in bank['voices']]==[108,108,1]
    else:
        assert meta['expected_masks']==masks(n)
    assert bank['gray_literals'][0][2:]==[0,0]
    x,y,z = bank['gray_readers'][0]
    gate = x+1,y,z
    world = {p:block_state(b) for p,b in load_structure(str(path)).items()}
    assert 'repeater' in world[gate]
    del world[gate]
    out.mkdir(parents=True)
    target = out/path.name
    save_schem(world,str(target))
    target.with_suffix('.json').write_bytes(path.with_suffix('.json').read_bytes())
    check(target,out,260000+n*1000)
    report = dict(source=sha256(path.read_bytes()).hexdigest(),removed=gate,modes={})
    for mode in ('silent','worldedit'):
        original,starts = sounds(root,path.stem,mode,meta)
        got,actions = sounds(out,path.stem,mode,meta)
        assert starts==actions
        # Identify each voice from its intact calls. Preserve all unison
        # copies by using physical positions rather than a pitch dictionary.
        voices = {}
        for t,p,i,k in original:
            if t>=starts[1]:
                continue
            delta = t-starts[0]-meta['sound_lead_gt']
            assert delta%2==0
            slot,offset = divmod(delta//2,64)
            voices.setdefault((offset,p,i,k),set()).add(slot)
        patterns = [{j for j,m in enumerate(masks(n)) if m>>lane&1}
                    for lane in range(len(bank['voices']))]
        lanes = [(patterns.index(slots),*site) for site,slots in voices.items()]
        assert Counter(lane for lane,*_ in lanes)=={j:v['boxes'] for j,v in enumerate(bank['voices'])}
        def expected(broken):
            return Counter((start+meta['sound_lead_gt']+128*j+2*offset,p,i,k)
                           for start in starts for j,mask in enumerate(masks(n,broken))
                           for lane,offset,p,i,k in lanes if mask>>lane&1)
        assert original==expected(False) and got==expected(True)
        assert {p for _,p,_,_ in got-original}=={p for lane,_,p,_,_ in lanes if lane<2}
        report['modes'][mode] = dict(passed=True,intact=original.total(),cut=got.total(),
                                     expected_masks=masks(n,True),rounds=2)
    (out/'control.json').write_text(json.dumps(report,indent=2),encoding='utf8')


if __name__=='__main__':
    if '--cut' in sys.argv:
        cut(Path(sys.argv[1]),Path(sys.argv[2]))
    else:
        run(Path(sys.argv[1]),int(sys.argv[2]),'--fork' in sys.argv,'--direct-only' in sys.argv)
