"""Generate the complete score; optional argument: fresh Paper origin."""
from build_tail import driver,main,load,save_schem,json,Path,pynbs,Counter
from miaunoteblock.fractal.logic.long_score import render,search
from miaunoteblock.fractal.logic.compact_main import build_main
import sys, hashlib
from zipfile import ZipFile,ZIP_DEFLATED

SRC=Path(r'C:\Users\MSI\Desktop\Big制作\Nbs\圣诞快乐劳伦斯先生.nbs')
OUT=Path('cache/out/lawrence')

def run(origin):
    OUT.mkdir(exist_ok=True,parents=True)
    raw=pynbs.read(str(SRC)); score=Counter((n.tick,n.instrument,n.key) for n in raw.notes)
    length=max(raw.header.song_length,max(score)[0]+1)
    period,start=search(score,length)
    print('phrase',start,period,flush=True)
    options=[]
    for width in range(48,65):
        try: w,m=render(score,length,period,start,width)
        except ValueError as err: print(width,err);continue
        if m['radius']<45.8:
            options.append((m['volume']+8*len(w),width,w,m))
    _,width,w,m=min(options)
    baseline=build_main(score,width)[2]
    m.update(source=str(SRC),source_hash=hashlib.sha256(SRC.read_bytes()).hexdigest(),tick_rate=2*raw.header.tempo,width=width,baseline=baseline)
    print({k:v for k,v in m.items() if k not in ('sites','bulbs','source')});print('sites',len(m['sites']))
    f=OUT/'Lawrence.json';g=f.with_suffix('.schem');save_schem(w,str(g));f.write_text(json.dumps(m),'utf8');load(f)
    if not origin:return
    d=driver;b=d.SERVER.parent/'feed_server';d.SERVER=b;d.PLUGIN_DIR=b/'plugins/PaperVerify';d.PLUGIN_JAR=b/'plugins/PaperVerify.jar';d.SERVER_PROPERTIES+='server-ip=127.0.0.1\n';d.JVM_FLAGS=['-Xms512M','-Xmx2G','-XX:+UseG1GC','-Djava.awt.headless=true']
    reports={}
    for i,mode in enumerate(('worldedit','silent')):
        x=origin+320*i
        if main([str(x),mode,'--sample',str(f)]):sys.exit(1)
        path=OUT.parent/'lr6'/f'summary_{mode}_{x}.json'
        data=json.loads(path.read_bytes());v=data[f.stem];v.pop('source')
        assert v['passed'] and len(v['launches'])==2 and all(t['passed'] for t in v['checks'].values())
        assert v['sha256']==hashlib.sha256(g.read_bytes()).hexdigest()
        reports[path.name]=data
    with ZipFile(OUT/'Lawrence.zip','w',ZIP_DEFLATED) as z:
        for k,v in reports.items():z.writestr(k,json.dumps(v,indent=2))
        m['source']=SRC.name
        z.write(g,g.name);z.writestr(f.name,json.dumps(m))
    with ZipFile(OUT/'Lawrence.zip') as z:
        assert len(z.namelist())==4 and z.testzip() is None
        digest=hashlib.sha256(z.read(g.name)).hexdigest()
        assert all(json.loads(z.read(name))[f.stem]['sha256']==digest for name in reports)

if __name__=='__main__':run(int(sys.argv[1]) if len(sys.argv)>1 else 0)
