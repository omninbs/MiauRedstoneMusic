from build_tail import samples,driver,main,load,save_schem,json,Path,select_decks,pynbs,Counter
import sys,math

if __name__=='__main__':
    args=[]
    p=Path('cache/out/phrase');p.mkdir(exist_ok=True,parents=True)
    for name,src in samples():
        if src.stat().st_size>90000: raise ValueError(name)
        raw=pynbs.read(str(src))
        if len(raw.notes)>5500 or max(Counter(n.tick for n in raw.notes).values())>20: raise ValueError(name)
        w,m=select_decks(str(src));assert m['radius']<46
        print(name,len(w),math.prod(m['size']),len(m['sites']),len(m['modules']),flush=True)
        f=p/f'Phrase_{name}.json';save_schem(w,str(f.with_suffix('.schem')));f.write_text(json.dumps(m),'utf8');load(f);args+=['--sample',str(f)]
    if len(sys.argv)>1:
        d=driver;b=d.SERVER.parent/'feed_server';d.SERVER=b;d.PLUGIN_DIR=b/'plugins/PaperVerify';d.PLUGIN_JAR=b/'plugins/PaperVerify.jar';d.SERVER_PROPERTIES+='server-ip=127.0.0.1\n';d.JVM_FLAGS=['-Xms512M','-Xmx2G','-XX:+UseG1GC','-Djava.awt.headless=true']
        for i,mode in enumerate(('worldedit','silent')):
            if main([str(int(sys.argv[1])+320*i),mode,*args]):sys.exit(1)
