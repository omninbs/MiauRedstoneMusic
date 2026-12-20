"""Exercise the production dense generator and optionally verify both pastes."""
import hashlib
import json
from pathlib import Path
import sys

import build_infill as prior
from build_infill import SRC, load, save_schem
from miaunoteblock.fractal import generate, load_song

OUT = Path('cache/out/dense_core')


def build():
    _, base, score, *_ = load(prior.OUT/'Infill.json')
    digest = hashlib.sha256(SRC.read_bytes()).hexdigest()
    if digest != base['source_hash']:
        raise ValueError('baseline belongs to another score')
    result = generate(load_song(str(SRC), native_ticks=True), 'dense')
    m = result.meta
    if not result.world:
        raise ValueError(m['error'])
    m.update(source=str(SRC), source_hash=digest,
             baseline={k:base[k] for k in ('size','blocks','volume','radius','sha256','repeaters')})
    assert m['volume'] < base['volume'] and len(m['sites']) <= len(base['sites'])
    assert sorted(t for *_,ts in m['sites'] for t in ts) == sorted(t for *_,ts in base['sites'] for t in ts)
    OUT.mkdir(exist_ok=True, parents=True)
    f = OUT/'Dense.json'
    save_schem(result.world, str(f.with_suffix('.schem')))
    f.write_text(json.dumps(m),'utf8')
    _, checked, expanded, *_ = load(f)
    assert expanded == score
    print(m['size'], len(m['sites']), m['density'], checked['sha256'], flush=True)
    return f, checked['sha256']


if __name__ == '__main__':
    path, sha = build()
    if len(sys.argv)>1:
        prior.previous.verify(path, sha, int(sys.argv[1]), archive=OUT/'Dense.zip')
