"""Compare independent modules, equal masks and common attacks on Paper."""
from hashlib import sha256
import json
from pathlib import Path
import sys

import pynbs
import report_dense_full
from paper_lr_acceptance import check
from paper_gray_program import verify_readers
from miaunoteblock.fractal.render import save_schem, world_bounds
from miaunoteblock.fractal.logic.dispatch_ir import DispatchCall, DispatchProgram, ModuleSpec
from miaunoteblock.fractal.logic.dispatch_emitter import emit_gray_dispatch


def program(overlap):
    masks = [3,3,12,12,12,15,3,0] if overlap else [3,12,12,3,3,12,12,3]
    common = tuple((t,2,40+t%4) for t in range(10))
    modules = [ModuleSpec(str(j),payload=common+((10,2,50+j),)) for j in range(4)]
    calls = [DispatchCall(t*64,str(j)) for t,mask in enumerate(masks)
             for j in range(4) if mask>>j&1]
    return DispatchProgram(modules,calls),masks


def run(root,overlap,share):
    root.mkdir(parents=True,exist_ok=False)
    prog,masks = program(overlap)
    name = 'overlap' if overlap else 'alternating'
    source = root/(name+'.nbs')
    data = pynbs.new_file(song_length=512,song_layers=4)
    data.layers = [pynbs.Layer(i) for i in range(4)]
    data.notes = [pynbs.Note(64*j+t,i,2,40+t%4 if t<10 else 50+i)
                  for j,mask in enumerate(masks) for t in range(11)
                  for i in range(4) if mask>>i&1]
    data.save(str(source))
    w,m = emit_gray_dispatch(prog,period=64,cycles=8,share_outputs=share)
    assert m['shared_outputs']==share and m['output_masks']==masks
    assert len(m['sites'])==(24 if share and not overlap else 44)
    assert m['physical_outputs']==(4 if not share else 2 if overlap else 3)
    target = root/(name+'_denseLR.schem')
    save_schem(w,str(target))
    info = dict(song=str(source.resolve()),source_sha256=sha256(source.read_bytes()).hexdigest(),
                notes=len(data.notes),ticks=512,note_blocks=len(m['sites']),blocks=len(w),
                size=world_bounds(w)['size'],volume=world_bounds(w)['volume'],
                repeaters=sum('repeater[' in s for s in w.values()),meta=m)
    target.with_suffix('.json').write_text(json.dumps(info),encoding='utf8')
    check(target,root,150000+5000*overlap+2000*share)
    report_dense_full.OUT = root
    row = report_dense_full.audit(target)
    assert row['passed'] and row['radius_at_ear']<46
    verify_readers(target,root,row,m)
    (root/'summary.json').write_text(json.dumps({target.stem:row},indent=2),encoding='utf8')


if __name__=='__main__':
    run(Path(sys.argv[1]),'--overlap' in sys.argv,'--share' in sys.argv)
