"""Build the full score with a middle replay bank, optionally run Paper."""
import hashlib
import json
from pathlib import Path
import sys
from unittest.mock import patch

import build_frequent as previous
from build_frequent import SRC, load, save_schem, plan, stagger, render
from miaunoteblock.fractal.logic.infill import middle

OUT = Path('cache/out/infill')


def build():
    _,base,score,*_ = load(previous.OUT/'Frequent.json')
    digest = hashlib.sha256(SRC.read_bytes()).hexdigest()
    if digest != base['source_hash']:
        raise ValueError('baseline belongs to another score')
    length = base['length']
    mined = stagger(score,plan(score,length))
    bank,audit = middle(score,mined)
    best = None
    for width in range(56,66):
        for lead in (21,23,26):
            try:
                world,m = render(score,length,*mined[:2],width,lead,mined=mined,infill=bank)
            except ValueError as exc:
                if 'overlap' in str(exc) or 'missing isolation' in str(exc): continue
                raise
            if m['radius']>=45.8 or any((x,y+1,z) in world for x,y,z,_ in m['sites']): continue
            key = (m['volume']+8*len(world),len(world),m['radius'],width,lead)
            if best is None or key<best[0]: best=key,world,m
    if not best: raise ValueError('no audible layout')
    key,world,m=best
    m.update(width=key[-2],lead=key[-1],source=str(SRC),source_hash=digest,
             tick_rate=base['tick_rate'],mining=dict(mined[-1],middle=audit),
             baseline=dict(sites=len(base['sites']),blocks=base['blocks'],volume=base['volume'],
                           radius=base['radius'],sha256=base['sha256']))
    assert m['volume']<base['volume'] and len(m['sites'])+bank.notes.total()==len(base['sites'])
    OUT.mkdir(exist_ok=True,parents=True)
    f=OUT/'Infill.json'
    save_schem(world,str(f.with_suffix('.schem')))
    f.write_text(json.dumps(m),'utf8')
    _,checked,expanded,*_=load(f)
    assert expanded==score
    print(key,m['size'],len(m['sites']),m['ear'],m['lever'],checked['sha256'],flush=True)
    return f,checked['sha256']


if __name__=='__main__':
    path,sha=build()
    if len(sys.argv)>1:
        with patch.object(previous,'OUT',OUT):
            previous.verify(path,sha,int(sys.argv[1]))
