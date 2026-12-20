from build_lr7 import CASES,Path,json,save_schem,select_decks
from paper_lr6 import load

if __name__=='__main__':
    p=Path('cache/out/joint');p.mkdir(exist_ok=True,parents=True)
    for name,ref,_ in CASES:
        src=json.loads((Path('cache/out/lr_sample_check_04')/(ref+'_decompose.json')).read_bytes())['song']
        w,m=select_decks(src)
        print(name,len(w),len(m['sites']),round(m['radius'],2),[h['period'] for h in m['holds']],[q['kind'] for q in m['modules']],flush=True)
        f=p/('Joint_'+name+'.json');save_schem(w,str(f.with_suffix('.schem')));f.write_text(json.dumps(m),'utf8');load(f)
