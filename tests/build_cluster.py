"""Fixed, bounded cross-song sample. Run with origin for serial Paper checks."""
from build_lr7 import CASES,Path,json,save_schem,select_decks
from paper_lr6 import load,driver,main,pynbs
from collections import Counter
import sys


def samples():
    base=Path('cache/out/lr_sample_check_04')
    for name,ref,_ in CASES:
        src=Path(json.loads((base/(ref+'_decompose.json')).read_bytes())['song'])
        yield name,src
    yield 'Paradise',src.parent/'The Other Side Of Paradise.nbs'
    yield 'Gongxi',src.parent/'恭喜发财（简短）.nbs'


def build(name,src):
    if src.stat().st_size>90000: raise ValueError('sample size')
    raw=pynbs.read(str(src));peak=max(Counter(n.tick for n in raw.notes).values())
    if len(raw.notes)>5500 or peak>20: raise ValueError('sample density')
    w,m=select_decks(str(src))
    print(name,len(w),len(m['sites']),round(m['radius'],2),m.get('bus',{}).get('shared_period'),m['tick_rate'],flush=True)
    if m['radius']>=46: raise ValueError('radius')
    f=Path('cache/out/cluster')/('Cluster_'+name+'.json');f.parent.mkdir(exist_ok=True,parents=True)
    save_schem(w,str(f.with_suffix('.schem')));f.write_text(json.dumps(m),'utf8');load(f)
    return f


if __name__=='__main__':
    args=[]
    for name,src in samples(): args+=['--sample',str(build(name,src))]
    if len(sys.argv)>1:
        d=driver;b=d.SERVER.parent/'feed_server';d.SERVER=b;d.PLUGIN_DIR=b/'plugins/PaperVerify';d.PLUGIN_JAR=b/'plugins/PaperVerify.jar';d.SERVER_PROPERTIES+='server-ip=127.0.0.1\n';d.JVM_FLAGS=['-Xms512M','-Xmx2G','-XX:+UseG1GC','-Djava.awt.headless=true']
        for i,mode in enumerate(('worldedit','silent')):
            if main([str(int(sys.argv[1])+320*i),mode,*args]):sys.exit(1)
