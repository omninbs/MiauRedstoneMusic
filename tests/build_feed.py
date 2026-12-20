from build_lr7 import CASES,Path,json,save_schem,select_decks
from paper_lr6 import load
from math import prod

if __name__=='__main__':
    p=Path('cache/out/feed');p.mkdir(exist_ok=True,parents=True)
    for name,ref,_ in CASES:
        src=json.loads((Path('cache/out/lr_sample_check_04')/(ref+'_decompose.json')).read_bytes())['song']
        w,m=select_decks(src)
        assert m['radius']<46 and m['modules'] and not any(v['feedback'] for v in m['modules'])
        print(name,len(w),m['size'],prod(m['size']),len(m['sites']),round(m['radius'],2),sum(r['length'] for r in m['holds']),m['packed']['notes'],[q['kind'] for q in m['modules']],flush=True)
        f=p/('Feed_'+name+'.json');save_schem(w,str(f.with_suffix('.schem')));f.write_text(json.dumps(m),'utf8');load(f)
