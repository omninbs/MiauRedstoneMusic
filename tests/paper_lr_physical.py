"""Run with a free Paper test origin: python tests/paper_lr_physical.py 832"""
import sys
import json
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from miaunoteblock.fractal.logic.physical import loop_pair, timed_pair, scheduler
from miaunoteblock.fractal.render import save_schem
from simulators.paper_verify import driver


def tones(s):
    return [(0,33+int(c)) for c in s]


def run(origin):
    out = Path('cache/out/lr_physical')
    out.mkdir(parents=True, exist_ok=True)
    w = {}
    args = []
    a,b = '015420320236','015420450236'
    parts = {'LR10':loop_pair(), 'AB':timed_pair(tones(a),tones(b)), 'carry':scheduler()}
    for i,(name,(blocks,p)) in enumerate(parts.items()):
        save_schem(blocks, str(out/f'{name}.schem'))
        w.update({(x+i*40,y,z):v for (x,y,z),v in blocks.items()})
        args += ['--lever',f'{p[0]+i*40},0,{p[2]}']
    save_schem(w,str(out/'bench.schem'))
    driver.print_sound_report = lambda *a: None
    driver.main(['--schem',str(out/'bench.schem'),'--origin',f'{origin},64,512',
                 '--lever-repeat','31','--lever-interval','80','--max-ticks','2520',
                 '--probe','8,0,5','--probe','9,0,5','--probe','9,0,6']+args)
    raw = (driver.SERVER/'result.json').read_bytes()
    (out/'trace.json').write_bytes(raw)
    r = json.loads(raw)
    expected = ['0'*10+'5'*14, a+b, '1212']
    for i,name in enumerate(parts):
        events = [(n['tick'],n['note']) for n in r['notes'] if (n['pos'][0]-origin+3)//40==i]
        print(name,len(parts[name][0]),len(events),events[:4],events[-4:])
        if i==2:
            ticks = [r['start_tick']+20+80*j+10+k for j in (14,30) for k in (0,2)]
        else:
            ticks = [events[j*24][0]+2*k for j in range(31) for k in range(24)]
            assert all(events[j*24][0] == r['start_tick']+20+80*j+6 for j in range(1,31))
        assert events == list(zip(ticks,map(int,expected[i]*(31 if i!=2 else 1)),strict=True))
    assert sum('OBSERVER:on' in s for s in r['probe_trace'])==31


if __name__ == '__main__':
    run(int(sys.argv[1]))
