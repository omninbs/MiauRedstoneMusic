"""Check both Gray mask inputs and every output for 16 and 32 launch pulses."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
import sys
import json
import pynbs

from paper_lr_acceptance import check
from report_lr_control import controls
import report_dense_full
from miaunoteblock.fractal.logic.branch_bank import BranchBank
from miaunoteblock.fractal.logic.multi_lr import place
from miaunoteblock.fractal.render import save_schem, world_bounds


def fixture(folder,n):
    starts = [64*j for j in range(n)]
    voice = tuple(Counter({(0,2,40+j):1}) for j in range(3))
    bank = BranchBank(voice,('prefix','prefix'),clock=True,gray=True)
    source = folder/f'cycle{n}.nbs'
    data = pynbs.new_file(song_length=64*n,song_layers=3)
    data.layers = [pynbs.Layer(i) for i in range(3)]
    data.notes = [pynbs.Note(t,j,2,40+j) for i,t in enumerate(starts)
                  for j in range(3) if i<n>>j]
    data.save(str(source))
    score = Counter((p.tick,p.instrument,p.key) for p in data.notes)
    w,m = place(score,[(bank,starts)],40,0)
    m['circuit'] = 'gray-test'
    target = folder/f'cycle{n}_denseLR.schem'
    save_schem(w,str(target))
    info = dict(song=str(source.resolve()),source_sha256=sha256(source.read_bytes()).hexdigest(),
                notes=score.total(),ticks=64*n,note_blocks=3,blocks=len(w),size=world_bounds(w)['size'],
                volume=world_bounds(w)['volume'],repeaters=sum('repeater[' in s for s in w.values()),meta=m)
    target.with_suffix('.json').write_text(json.dumps(info),encoding='utf8')
    return target


def run(folder,replay=False):
    report_dense_full.OUT = folder
    if not replay:
        folder.mkdir(parents=True,exist_ok=False)
    results = {}
    for n in (16,32):
        if not replay:
            check(fixture(folder,n),folder,71000+100*n)
        target = folder/f'cycle{n}_denseLR.schem'
        results[target.stem] = row = report_dense_full.audit(target)
        print(n,row['passed'],row['source_events'],flush=True)
    (folder/'summary.json').write_text(json.dumps(results,indent=2),encoding='utf8')
    controls(folder,folder)


if __name__=='__main__':
    run(Path(sys.argv[1]),'--replay' in sys.argv)
