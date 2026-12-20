from build_lr7 import CASES,Path,json,save_schem,select_decks
from paper_lr6 import load,driver,main
from math import prod

if __name__=='__main__':
    import sys
    p=Path('cache/out/regions');p.mkdir(exist_ok=True,parents=True)
    args=[]
    for name,ref,_ in CASES:
        src=json.loads((Path('cache/out/lr_sample_check_04')/(ref+'_decompose.json')).read_bytes())['song']
        w,m=select_decks(src)
        print(name,[(v['first'],v['gap']) for v in m['modules'] if v['first']>=60],len(w),m['size'],prod(m['size']),len(m['sites']),round(m['radius'],2),sum(len(t) for x,y,z,t in m['sites'] if y==0),sum(len(q['joins']) for q in m['modules']),flush=True)
        f=p/('Regions_'+name+'.json');save_schem(w,str(f.with_suffix('.schem')));f.write_text(json.dumps(m),'utf8');load(f);args+=['--sample',str(f)]
    if len(sys.argv)>1:
        d=driver;b=d.SERVER.parent/'feed_server';d.SERVER=b;d.PLUGIN_DIR=b/'plugins/PaperVerify';d.PLUGIN_JAR=b/'plugins/PaperVerify.jar';d.SERVER_PROPERTIES+='server-ip=127.0.0.1\n';d.JVM_FLAGS=['-Xms512M','-Xmx2G','-XX:+UseG1GC','-Djava.awt.headless=true']
        for i,mode in enumerate(('worldedit','silent')):
            if main([str(int(sys.argv[1])+320*i),mode,*args]):sys.exit(1)
