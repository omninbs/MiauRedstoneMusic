"""Compare eight long input pulses, including release and paste transients."""
from collections import Counter
import json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from miaunoteblock.fractal.logic.templates import get
from miaunoteblock.fractal.logic.physical import _support,_bulb,_comp,_note
from miaunoteblock.fractal.logic.rule90 import transitions
from miaunoteblock.fractal.render import save_schem
from simulators.paper_verify import driver


def run(origin, mode):
    w=get('LR-调度器-元胞自动机规则90').blocks.copy()
    for x in range(2,10):
        w[x,1,5]='minecraft:redstone_wire[north=none,south=none,east=side,west=side,power=0]'
    w[5,0,1]='minecraft:lever[face=floor,facing=south,powered=false]'
    # Separate test lane. Paste the comparator before its observer.
    w[1,0,10]=w[5,0,1]
    w[2,0,10]=_bulb(False)
    w[3,0,10]=_comp('west')
    w[4,0,10]='minecraft:observer[facing=west,powered=false]'
    _note(w,(5,0,10),(0,40))
    p=Path('cache/out/rule90');p.mkdir(parents=True,exist_ok=True)
    save_schem(_support(w),str(p/'filter.schem'))
    driver.print_sound_report=lambda *a:None
    driver.main(['--schem',str(p/'filter.schem'),'--origin',f'{origin},64,512','--lever=5,0,1','--lever=1,0,10','--lever-delay','160','--lever-repeat','16','--lever-interval','20','--max-ticks','530','--paste-mode',mode])
    data=(driver.SERVER/'result.json').read_bytes();(p/f'filter_{mode}.json').write_bytes(data)
    r=json.loads(data);y=r['lever_actions'][0]['pos'][1];t=r['start_tick']+160
    expected=Counter(f'{t+(j-1)*40+2}:{origin+10-2*i},{y},516={str(bool(lit)).lower()}' for j,i,lit in transitions(4,8))
    seen=Counter(e for e in r['bulb_trace'] if ',516=' in e)
    assert expected==seen,(expected-seen,seen-expected)
    times=[e['tick']-t for e in r['note_events']]
    assert times==[40*j+3 for j in range(8)],times
    print(mode,seen.total(),times)


if __name__=='__main__':
    run(int(sys.argv[1]),sys.argv[2])
