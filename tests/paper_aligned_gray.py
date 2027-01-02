"""A/B test the automatic aligned Gray candidate with the same percussion NBS."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys
from unittest.mock import patch

import pynbs
from paper_lr_acceptance import check
import report_dense_full
from miaunoteblock.fractal.logic.multi_lr import compile_multi
from miaunoteblock.fractal.render import save_schem, world_bounds
from miaunoteblock.fractal import load_song


def source(path, *, fork=False):
    data = pynbs.new_file(song_length=2048,song_layers=6)
    data.layers = [pynbs.Layer(i) for i in range(6)]
    data.notes = []
    for j in range(32):
        g = j^(j>>1)
        data.notes.append(pynbs.Note(64*j,0,2,33))
        for t in range(36):
            masks = (g&5==0,g&9==0) if fork else ((g&5) in (1,4),g&10==2)
            for k,enabled in enumerate(masks):
                if enabled:
                    key = 40+k if t%5==0 else 34+k*11+(t*7+t//5)%11
                    for layer in range(3):
                        data.notes.append(pynbs.Note(64*j+2+t,3*k+layer,2,key))
    data.save(str(path))


def build(root,enabled):
    root.mkdir(parents=True,exist_ok=False)
    path = root/'variants.nbs'
    source(path)
    song = load_song(str(path),native_ticks=True)
    score = Counter((n.tick,n.instrument,n.key) for n in song.notes)
    if enabled:
        w,m = compile_multi(score,[])
        assert m['gray_drives_music'] and m['gray_alignment']['cycles']==32
    else:
        with patch('miaunoteblock.fractal.logic.aligned_gray.refine_gray',lambda s,b,e:b):
            w,m = compile_multi(score,[])
    m['circuit'] = 'dense-lr-multi-program'
    target = root/'variants_denseLR.schem'
    save_schem(w,str(target))
    info = dict(song=str(path.resolve()),source_sha256=sha256(path.read_bytes()).hexdigest(),
                notes=score.total(),ticks=2048,note_blocks=len(m['sites']),blocks=len(w),
                size=world_bounds(w)['size'],volume=world_bounds(w)['volume'],
                repeaters=sum('repeater[' in s for s in w.values()),meta=m)
    target.with_suffix('.json').write_text(json.dumps(info),encoding='utf8')
    print(enabled,info['note_blocks'],len(w),m['radius'],m.get('gray_alignment'),flush=True)
    return target


def run(root,enabled):
    path = build(root,enabled)
    check(path,root,115000+5000*enabled)
    report_dense_full.OUT = root
    row = report_dense_full.audit(path)
    assert row['passed'] and row['radius_at_ear']<46
    if enabled:
        from paper_gray_program import verify_readers
        verify_readers(path,root,row,json.loads(path.with_suffix('.json').read_bytes())['meta'])
    (root/'summary.json').write_text(json.dumps({path.stem:row},indent=2),encoding='utf8')


if __name__=='__main__':
    run(Path(sys.argv[1]),'--enabled' in sys.argv)
