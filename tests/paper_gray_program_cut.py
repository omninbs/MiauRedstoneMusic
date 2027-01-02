"""Open the least significant literal on a non-contiguous output of mask8."""
from hashlib import sha256
import json
from pathlib import Path
import sys
from paper_lr_cut import block_state, check, load_structure, save_schem, sounds


def run(root, out, *, shared=False):
    path = root/('overlap_denseLR.schem' if shared else 'mask8_denseLR.schem')
    meta = json.loads(path.with_suffix('.json').read_bytes())['meta']
    bank = meta['routes'][0]['bank']
    if shared:
        assert meta['shared_outputs'] and meta['output_masks']==[3,3,12,12,12,15,3,0]
    assert meta['physical_masks' if shared else 'expected_masks']==[1,1,2,2,2,3,1,0]
    index = bank['gray_literals'].index([0,1,0,1])
    x,y,z = bank['gray_readers'][index]
    pos = x+1,y,z
    world = {p:block_state(b) for p,b in load_structure(str(path)).items()}
    assert 'repeater' in world.pop(pos)
    out.mkdir(parents=True,exist_ok=False)
    modified = out/path.name
    save_schem(world,str(modified))
    modified.with_suffix('.json').write_bytes(path.with_suffix('.json').read_bytes())
    check(modified,out,107000)
    report = dict(removed=pos,source=sha256(path.read_bytes()).hexdigest(),modes={})
    for mode in ('silent','worldedit'):
        original,starts = sounds(root,path.stem,mode,meta)
        got,actions = sounds(out,path.stem,mode,meta)
        assert actions==starts and original.total()==(352 if shared else 16)
        want = original.copy()
        # With the low test disconnected the high bit alone selects
        # ordinals 4..7. Output zero previously played only 5 and 6 there.
        for launch in starts:
            first = launch+meta['sound_lead_gt']
            phrase = [(e,n) for e,n in original.items() if first<=e[0]<first+128]
            assert sum(n for _,n in phrase)==(22 if shared else 1)
            if shared:
                assert {e[3]+33 for e,n in phrase if e[0]==first+20}=={50,51}
            for j in (4,7):
                for e,n in phrase:
                    want[e[0]+128*j,*e[1:]] += n
        assert want==got
        report['modes'][mode]=dict(passed=True,intact=original.total(),cut=got.total(),
                                   extra_ordinals=[4,7],rounds=2)
    (out/'control.json').write_text(json.dumps(report,indent=2),encoding='utf8')


if __name__=='__main__':
    run(Path(sys.argv[1]),Path(sys.argv[2]),shared='--shared' in sys.argv)
