"""Render the same eight banks in a smaller envelope, then verify both pastes."""
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import sys

import build_infill as prior
from build_infill import SRC, load, save_schem, plan, stagger, render, middle
from miaunoteblock.fractal.logic.dense_score import Density

OUT=Path('cache/out/dense_core')


def build():
    _,base,score,*_=load(prior.OUT/'Infill.json')
    digest=hashlib.sha256(SRC.read_bytes()).hexdigest()
    if digest!=base['source_hash']: raise ValueError('baseline belongs to another score')
    mined=stagger(score,plan(score,base['length']))
    bank,audit=middle(score,mined)
    best=None
    for width in range(56,65):
        for density in (Density(),Density(600,90),Density(240,100),Density(320,120),
                        Density(320,90,213),Density(450,90),Density(600,120)):
            try:
                world,m=render(score,base['length'],*mined[:2],width,21,mined=mined,infill=bank,dense=density)
            except ValueError as exc:
                if 'overlap' in str(exc) or 'blocked note' in str(exc): continue
                raise
            if m['radius']>=45.8 or any((x,y+1,z) in world for x,y,z,_ in m['sites']): continue
            key=(m['volume']+4*len(world),len(world),m['radius'],width)
            if best is None or key<best[0]: best=key,world,m,density
    if not best: raise ValueError('no audible layout')
    key,world,m,density=best
    m.update(width=key[-1],lead=21,source=str(SRC),source_hash=digest,
             tick_rate=base['tick_rate'],mining=dict(mined[-1],middle=audit),density=asdict(density),
             baseline={k:base[k] for k in ('size','blocks','volume','radius','sha256','repeaters')})
    assert m['volume']<base['volume'] and sorted(p[3] for p in m['sites'])==sorted(p[3] for p in base['sites'])
    OUT.mkdir(exist_ok=True,parents=True)
    f=OUT/'Dense.json'
    save_schem(world,str(f.with_suffix('.schem')))
    f.write_text(json.dumps(m),'utf8')
    _,checked,expanded,*_=load(f)
    assert expanded==score
    print(key,m['size'],len(m['sites']),m['ear'],m['lever'],density,m['banks'][-1],checked['sha256'],flush=True)
    return f,checked['sha256']


if __name__=='__main__':
    path,sha=build()
    if len(sys.argv)>1:
        prior.previous.verify(path,sha,int(sys.argv[1]),archive=OUT/'Dense.zip')
