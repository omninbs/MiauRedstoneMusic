"""Build a separate full score, then validate with two Paper starts per mode."""
import hashlib
import json
import sys
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
from build_lawrence import SRC, OUT as PREVIOUS, driver, main, load, save_schem, pynbs, Counter
from miaunoteblock.fractal.logic.long_score import render
from miaunoteblock.fractal.logic.frequent import plan, stagger

OUT = Path('cache/out/frequent_stagger')


def build():
    raw = pynbs.read(str(SRC))
    score = Counter((n.tick,n.instrument,n.key) for n in raw.notes)
    length = max(raw.header.song_length, max(score)[0]+1)
    source_hash = hashlib.sha256(SRC.read_bytes()).hexdigest()
    _,base,previous,*_ = load(PREVIOUS/'Lawrence.json')
    assert previous == score and base['source_hash'] == source_hash
    mined = stagger(score,plan(score,length))
    choices = []
    for width in range(46,66):
        try:
            w,m = render(score,length,*mined[:2],width,mined=mined)
        except ValueError as err:
            print('skip',width,err)
            continue
        if m['radius'] >= 45.8 or any((x,y+1,z) in w for x,y,z,_ in m['sites']):
            continue
        choices.append(((len(m['sites']),m['volume']+8*len(w),m['radius'],width),w,m))
    key,w,m = min(choices,key=lambda item:item[0])
    m.update(source=str(SRC),source_hash=source_hash,tick_rate=2*raw.header.tempo,
             width=key[-1],mining=mined[-1],baseline=dict(sites=len(base['sites']),
             blocks=base['blocks'],volume=base['volume'],radius=base['radius']))
    OUT.mkdir(parents=True,exist_ok=True)
    f = OUT/'Frequent.json'
    save_schem(w,str(f.with_suffix('.schem')))
    f.write_text(json.dumps(m),'utf8')
    _,checked,expected,*_ = load(f)
    assert expected == score and len(m['sites']) < len(base['sites'])
    print('width',key[-1],m['size'],len(w),m['radius'],m['volume'],len(m['sites']),
          [(b['starts'],b['stats']['notes']) for b in m['banks']],flush=True)
    return f,checked['sha256']


def verify(f,digest,origin,*,archive=None):
    d=driver
    b=d.SERVER.parent/'feed_server'
    d.SERVER=b
    d.PLUGIN_DIR=b/'plugins/PaperVerify'
    d.PLUGIN_JAR=b/'plugins/PaperVerify.jar'
    d.SERVER_PROPERTIES+='server-ip=127.0.0.1\n'
    d.JVM_FLAGS=['-Xms512M','-Xmx2G','-XX:+UseG1GC','-Djava.awt.headless=true']
    reports={}
    for i,mode in enumerate(('worldedit','silent')):
        x=origin+320*i
        if main([str(x),mode,'--sample',str(f)]): raise SystemExit(1)
        path=OUT.parent/'lr6'/f'summary_{mode}_{x}.json'
        data=json.loads(path.read_bytes())
        v=data[f.stem]
        v.pop('source')
        assert v['passed'] and len(v['launches'])==2 and not v['errors']
        assert all(t['passed'] for t in v['checks'].values())
        assert v['checks']['note_events_sites']['matched']==2*v['notes'] and v['sha256']==digest
        reports[path.name]=data
    g=f.with_suffix('.schem')
    m=json.loads(f.read_bytes())
    m['source']=SRC.name
    assert m['source_hash']==hashlib.sha256(SRC.read_bytes()).hexdigest()
    if archive is None: archive=OUT/'Frequent.zip'
    with ZipFile(archive,'w',ZIP_DEFLATED) as z:
        for name,data in reports.items(): z.writestr(name,json.dumps(data,indent=2))
        z.write(g,g.name)
        z.writestr(f.name,json.dumps(m))
    with ZipFile(archive) as z:
        assert len(z.namelist())==4 and z.testzip() is None
        assert hashlib.sha256(z.read(g.name)).hexdigest()==digest
        assert all(json.loads(z.read(name))[f.stem]['sha256']==digest for name in reports)


if __name__=='__main__':
    path,sha=build()
    if len(sys.argv)>1: verify(path,sha,int(sys.argv[1]))
