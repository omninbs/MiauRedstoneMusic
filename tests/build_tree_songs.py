from build_tail import samples,driver,main,load,save_schem,json,Path,pynbs,Counter
from miaunoteblock.fractal.logic.phrase_tree import decompose
from miaunoteblock.fractal.logic.tree_layout import compile_tree
import math,sys,zipfile,hashlib


def select(raw):
    score=Counter((n.tick,n.instrument,n.key) for n in raw.notes)
    length=max(max(score)[0]+1,raw.header.song_length)
    tree=decompose(score,length,depth=2,siblings=1)
    best=None
    while True:
        for width in (36,44,52,60,66):
            for layout in ('compact','conveyor'):
                try: w,m=compile_tree(tree,width,layout)
                except ValueError as e:
                    if not str(e).startswith(('missing isolation','overlap','blocked note')): raise
                    continue
                if m['radius']>=46 or m['size'][2]>=126: continue
                key=(math.prod(m['size']),len(w))
                if best is None or key<best[0]: best=key,w,m
        if best or not tree.children: return best
        if tree.children[0].children: tree=decompose(score,length,depth=1,siblings=1)
        else: tree=decompose(score,length,depth=0)


def build(origin):
    p=Path('cache/out/tree_songs');p.mkdir(exist_ok=True,parents=True)
    args=[];files=[]
    for name,src in samples():
        raw=pynbs.read(str(src));assert len(raw.notes)<=5500
        result=select(raw)
        if not result: print(name,'no fit');continue
        key,w,m=result
        print(name,key,m['layout'],m['size'],len(m['sites']),round(m['radius'],2),[v['span'] for v in m['ports']],flush=True)
        m.update(source=str(src),tick_rate=raw.header.tempo*2)
        f=p/f'Tree_{name}.json';save_schem(w,str(f.with_suffix('.schem')));f.write_text(json.dumps(m),'utf8');load(f);args+=['--sample',str(f)];files.append(f)
    if not origin or not files:return
    d=driver;b=d.SERVER.parent/'feed_server';d.SERVER=b;d.PLUGIN_DIR=b/'plugins/PaperVerify';d.PLUGIN_JAR=b/'plugins/PaperVerify.jar';d.SERVER_PROPERTIES+='server-ip=127.0.0.1\n';d.JVM_FLAGS=['-Xms512M','-Xmx2G','-XX:+UseG1GC','-Djava.awt.headless=true']
    reports=[]
    for i,mode in enumerate(('worldedit','silent')):
        x=origin+320*i
        if main([str(x),mode,*args]):sys.exit(1)
        reports.append(p.parent/'lr6'/f'summary_{mode}_{x}.json')
    with zipfile.ZipFile(p/'TreeSongs.zip','w',zipfile.ZIP_DEFLATED) as z:
        for r in reports:
            data=json.loads(r.read_bytes())
            for f in files:
                v=data[f.stem];v.pop('source');assert v['passed'] and v['sha256']==hashlib.sha256(f.with_suffix('.schem').read_bytes()).hexdigest()
            z.writestr(r.name,json.dumps(data))
        for f in files:
            m=json.loads(f.read_bytes());m.pop('source');g=f.with_suffix('.schem');z.write(g,g.name);z.writestr(f.name,json.dumps(m))

if __name__=='__main__':build(int(sys.argv[1]) if len(sys.argv)>1 else 0)
