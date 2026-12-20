"""Build bounded multi-region fixtures. Recheck each schematic before Paper playback."""
import hashlib
import json
from math import prod
from pathlib import Path
import sys
from zipfile import ZipFile, ZIP_DEFLATED

from build_tail import Counter, driver, load, main, pynbs, samples, save_schem
from miaunoteblock.fractal.logic.phrase_tree import decompose
from miaunoteblock.fractal.logic.tree_select import compile_forest

OUT = Path('cache/out/forest')


def metrics(m):
    return dict(volume=prod(m['size']), blocks=m['blocks'], sites=len(m['sites']),
                repeaters=m['repeaters'], bulbs=len(m['bulbs']),
                tail=sum(4*t>=3*m['length'] for *_,ts in m['sites'] if len(ts)>1 for t in ts))


def select(score, length):
    tree = decompose(score, length, depth=1, siblings=2)
    best = None
    for width in range(36, 67, 2):
        for mode in ('compact','conveyor'):
            try:
                w,m = compile_forest(tree,width,mode)
            except ValueError as exc:
                if not str(exc).startswith(('missing isolation','overlap','blocked note','riser budget')): raise
                continue
            if m['radius']>=46 or m['size'][2]>=126: continue
            key=(prod(m['size'])+8*len(w),len(w))
            if best is None or key<best[0]: best=key,w,m
    if best is None: raise ValueError('no legal regional layout')
    return best[1:]


def run(origin=0):
    OUT.mkdir(exist_ok=True,parents=True)
    files=[]; audit={}
    for name,src in samples():
        if src.stat().st_size>90000: raise ValueError('sample size')
        raw=pynbs.read(str(src))
        if len(raw.notes)>5500 or max(Counter(n.tick for n in raw.notes).values())>20: raise ValueError('sample density')
        score=Counter((n.tick,n.instrument,n.key) for n in raw.notes)
        w,m=select(score,max(max(score)[0]+1,raw.header.song_length))
        m.update(source=str(src),tick_rate=raw.header.tempo*2)
        f=OUT/f'Forest_{name}.json'
        save_schem(w,str(f.with_suffix('.schem')))
        f.write_text(json.dumps(m),'utf8')
        _,actual,*_=load(f)
        _,old,*_=load(OUT.parent/'tree_songs'/f'Tree_{name}.json')
        audit[name]=dict(before=metrics(old),after=metrics(actual),sha256=actual['sha256'],
                         width=m['width'],layout=m['layout'],size=m['size'],ports=m['ports'],
                         ear=m['ear'],radius=m['radius'],rate=m['tick_rate'])
        print(name,metrics(actual),m['layout'],m['size'],round(m['radius'],2),flush=True)
        files.append(f)
    if len(files)!=7: raise ValueError('incomplete suite')
    for key in ('before','after'):
        print(key,dict(sum((Counter(r[key]) for r in audit.values()),Counter())))
    if not origin:return
    d=driver
    b=d.SERVER.parent/'feed_server'
    d.SERVER=b; d.PLUGIN_DIR=b/'plugins/PaperVerify'; d.PLUGIN_JAR=b/'plugins/PaperVerify.jar'
    d.SERVER_PROPERTIES+='server-ip=127.0.0.1\n'
    d.JVM_FLAGS=['-Xms512M','-Xmx2G','-XX:+UseG1GC','-Djava.awt.headless=true']
    args=[item for f in files for item in ('--sample',str(f))]
    reports={}
    for i,mode in enumerate(('worldedit','silent')):
        x=origin+320*i
        if main([str(x),mode,*args]):sys.exit(1)
        path=OUT.parent/'lr6'/f'summary_{mode}_{x}.json'
        data=json.loads(path.read_bytes())
        for f in files:
            v=data[f.stem];v.pop('source')
            assert v['passed'] and len(v['launches'])==2 and all(t['passed'] for t in v['checks'].values())
            assert v['sha256']==hashlib.sha256(f.with_suffix('.schem').read_bytes()).hexdigest()
        reports[path.name]=data
    (OUT/'audit.json').write_text(json.dumps(audit,indent=2),'utf8')
    with ZipFile(OUT/'Forest.zip','w',ZIP_DEFLATED) as z:
        z.write(OUT/'audit.json','audit.json')
        for k,v in reports.items(): z.writestr(k,json.dumps(v,indent=2))
        for f in files:
            m=json.loads(f.read_bytes());m.pop('source')
            g=f.with_suffix('.schem');z.write(g,g.name);z.writestr(f.name,json.dumps(m))
    with ZipFile(OUT/'Forest.zip') as z:
        assert len(z.namelist())==17 and z.testzip() is None
        for name,r in audit.items(): assert hashlib.sha256(z.read(f'Forest_{name}.schem')).hexdigest()==r['sha256']


if __name__=='__main__': run(int(sys.argv[1]) if len(sys.argv)>1 else 0)
