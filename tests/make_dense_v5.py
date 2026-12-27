from pathlib import Path
import json
from miaunoteblock.fractal import generate,load_song
from miaunoteblock.fractal.logic import multi_lr
from miaunoteblock.fractal.logic.compact_main import build_main as old_main
from miaunoteblock.fractal.render import save_schem

_original=multi_lr.build_main
def faithful(*args,**kwargs):
    if kwargs.get('tracks') is not None:
        return old_main(*args,**kwargs)
    return _original(*args,**kwargs)
multi_lr.build_main=faithful
out=Path('cache/out/dense_full/v5');out.mkdir(exist_ok=True)
for src in sorted(Path('examples').glob('*_denseLR.schem')):
    nbs=Path(str(src).replace('_denseLR.schem','.nbs'))
    result=generate(load_song(str(nbs),native_ticks=True),layout='dense',options={'dense_strategy':'lr-only'})
    dest=out/src.name;save_schem(result.world,str(dest))
    report={'song':str(nbs),'layout':'dense','notes':result.meta['notes'],'ticks':result.meta['length'],
        'size':list(result.meta['size']),'volume':result.meta['volume'],'blocks':len(result.world),
        'note_blocks':sum('note_block[' in x for x in result.world.values()),
        'repeaters':sum(x.startswith('minecraft:repeater') for x in result.world.values()),
        'launch':[list(result.meta['lever'])],'output':str(dest),'meta':result.meta}
    dest.with_suffix('.json').write_text(json.dumps(report,ensure_ascii=False),encoding='utf8')
