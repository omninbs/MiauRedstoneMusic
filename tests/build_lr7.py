from pathlib import Path
import sys,json
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from miaunoteblock.fractal.logic.decks import select_decks
from miaunoteblock.fractal.render import save_schem
from paper_native_lr import CASES

if __name__=='__main__':
    p=Path('cache/out/lr7');p.mkdir(exist_ok=True,parents=True)
    for short,ref,_ in CASES:
        src=json.loads((Path('cache/out/lr_sample_check_04')/(ref+'_decompose.json')).read_bytes())['song']
        w,r=select_decks(src)
        print(short,r['radius'],len(r['modules']),flush=True)
        f=p/('MiauLR7_'+short);save_schem(w,str(f)+'.schem');f.with_suffix('.json').write_text(json.dumps(r),'utf8')
