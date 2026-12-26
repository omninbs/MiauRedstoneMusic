"""Measure actual LR Rule-90 copper-bulb periods on Paper."""
from collections import Counter, defaultdict
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from miaunoteblock.fractal.logic.templates import get
from miaunoteblock.fractal.logic.physical import _support, _bulb, _comp
from miaunoteblock.fractal.render import save_schem
from simulators.paper_verify import driver


def build(n):
    # Existing template has four synchronous bulb cells. For a larger fixture,
    # clone the cell's bulb/comparator pair and preserve the shared input bus.
    w = get('LR-调度器-元胞自动机规则90').blocks.copy()
    bulbs = sorted(p for p,b in w.items() if b.startswith('minecraft:waxed_copper_bulb'))
    if n < 1 or n > len(bulbs):
        raise ValueError('fixture currently supports 1..4 cells')
    keep = set(bulbs[:n])
    for p in bulbs[n:]:
        w.pop(p, None)
        w.pop((p[0]+1,p[1],p[2]), None)
    # Explicit common bus, then an observation lane for the first state.
    for x in range(2, 10):
        w[x,1,5] = 'minecraft:redstone_wire[north=none,south=none,east=side,west=side,power=0]'
    w[5,0,1] = 'minecraft:lever[face=floor,facing=south,powered=false]'
    w[1,0,10] = w[5,0,1]
    w[2,0,10] = _bulb(False)
    w[3,0,10] = _comp('west')
    w[4,0,10] = 'minecraft:observer[facing=west,powered=false]'
    p = Path('cache/out/rule90_periods'); p.mkdir(parents=True, exist_ok=True)
    target = p / f'n{n}.schem'; save_schem(_support(w), str(target))
    return target


def run(n, mode, origin):
    target = build(n)
    driver.print_sound_report = lambda *a: None
    driver.main(['--schem', str(target), '--origin', f'{origin},64,512',
                 '--lever=5,0,1', '--lever=1,0,10', '--lever-delay', '160',
                 '--lever-repeat', '64', '--lever-interval', '20',
                 '--max-ticks', '1450', '--paste-mode', mode])
    data = json.loads((driver.SERVER/'result.json').read_bytes())
    trace = [e for e in data['bulb_trace'] if ',516=' in e]
    # bulb_trace is an edge stream, not a sampled state vector. Reconstruct
    # all bulbs after every common clock edge before measuring the cycle.
    parsed = []
    for e in trace:
        head, value = e.rsplit('=', 1)
        tick_s, coord = head.split(':', 1)
        x = int(coord.split(',')[0])
        parsed.append((int(tick_s), x, value == 'true'))
    xs = sorted({x for _,x,_ in parsed})
    state = {x: False for x in xs}
    samples = []
    for tick in sorted({t for t,_,_ in parsed}):
        for t,x,v in parsed:
            if t == tick: state[x] = v
        samples.append((tick, tuple(state[x] for x in xs)))
    vectors = [v for _,v in samples]
    period = None
    for p in range(1, 65):
        if len(vectors) >= 2*p and vectors[:2*p] == vectors[:p] * 2:
            period = p; break
    result = {'n': n, 'mode': mode, 'trace': len(trace), 'bulb_count': len(xs),
              'period_clock_edges': period, 'sample_ticks': [t for t,_ in samples[:20]],
              'sample_vectors': [list(v) for v in vectors[:20]],
              'note_events': len(data.get('note_events', []))}
    out = Path('cache/out/rule90_periods') / f'n{n}_{mode}.json'
    out.write_text(json.dumps(result, indent=2), 'utf8')
    print(json.dumps(result, ensure_ascii=False), flush=True)
    return result


if __name__ == '__main__':
    origin = int(sys.argv[1]) if len(sys.argv) > 1 else 47600
    mode = sys.argv[2] if len(sys.argv) > 2 else 'worldedit'
    for n in range(1, 5):
        run(n, mode, origin + 320*n)
