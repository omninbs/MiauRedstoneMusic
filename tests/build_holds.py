from build_lr7 import CASES,Path,json,save_schem
from miaunoteblock.fractal.logic.decks import compile_decks

if __name__=='__main__':
    p=Path('cache/out/holds');p.mkdir(exist_ok=True,parents=True)
    for name,ref,_ in CASES:
        if name not in ('Crowd','WeNever'): continue
        src=json.loads((Path('cache/out/lr_sample_check_04')/(ref+'_decompose.json')).read_bytes())['song']
        choices=[compile_decks(src,d,mode='hold') for d in (48,54,58)]
        w,m=min(choices,key=lambda pair:(pair[1]['radius']>=46,len(pair[0])))
        print(name,len(w),len(m['sites']),m['radius'],len(m['holds']),flush=True)
        f=p/('Hold_'+name);save_schem(w,str(f)+'.schem');f.with_suffix('.json').write_text(json.dumps(m),'utf8')
