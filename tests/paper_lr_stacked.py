"""Generate WorldEdit samples, re-import, and check two lever launches on Paper."""
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from miaunoteblock.fractal.logic.program import compile_program
from miaunoteblock.fractal.logic.stacked import compile_stacked
from miaunoteblock.fractal.nbs import load_song
from miaunoteblock.fractal.render import save_schem, world_bounds
from simulators.paper_verify import driver, structure
from simulators.paper_verify.oracle import actual_events

# name, previous report, start, exclusive stop (None = end), row width, axis cap
CASES = [
    ('MiauLR_01_Crowd', 'Someone_in_the_crowd', 0, None, 52, 76),
    ('MiauLR_02_Montagem', 'Montagem_Miau', 0, None, 60, 76),
    ('MiauLR_03_WeNever', 'We Never精简', 861, 984, 32, 50),
    ('MiauLR_04_Gouzhi', '勾指起誓', 708, 912, 36, 54),
    ('MiauLR_05_Shimian', '失眠', 480, 672, 36, 54),
]


def layouts():
    for name, ref, start, stop, width, limit in CASES:
        path = Path('cache/out/lr_sample_check_04') / f'{ref}_decompose.json'
        report = json.loads(path.read_bytes())
        song = load_song(report['song'])
        end = song.redstone_ticks if stop is None else stop
        world, meta = compile_stacked(song, start, end, report, widths=(width,), limit=limit)
        meta.update(source=ref, full_song=stop is None)
        expected = [(n.tick-start, *n.pitch_key) for n in song.notes if start <= n.tick < end]
        yield name, world, meta, expected
    bank = [[(inst, 33+k) for k in keys] for inst, keys in [
        (0,[7,11,14,19,14,11,7,11]), (1,[0,7,12,7,0,7,12,7]),
        (13,[5,9,12,17,12,9,5,9]), (15,[7,9,11,14,16,14,11,7])]]
    modules = {name: [(t, *tone) for t, tone in enumerate(row)]
               for name, row in zip('ABCD', bank)}
    calls = list(zip([0, 8, 16, 26, 34, 44, 52, 60], 'ABACADBC'))
    world, meta = compile_program(modules, calls)
    expected = [(t+off, i, key) for t, name in calls for off, i, key in modules[name]]
    meta.update(choice='ABACADBC', turns=0)
    yield 'MiauLR_06_Copper', world, meta, expected


def generate(out):
    out.mkdir(parents=True, exist_ok=True)
    records = {}
    for name, w, m, expected in layouts():
        x, y, z = m['lever']
        assert (x, y-1, z) not in w
        w[x, y-1, z] = 'minecraft:yellow_concrete'
        low = world_bounds(w)['min']
        # Place the marker at X/Z paste origin, all blocks at or above paste Y.
        w = {(a-x, b-low[1], c-z): state for (a,b,c), state in w.items()}
        path = out/f'{name}.schem'
        save_schem(w, str(path))
        assert len(w) == m['blocks'] + 1 and len(expected) == m['notes']
        m.update(lever=(0, y-low[1], 0), size=world_bounds(w)['size'], pasted_blocks=len(w),
                 note_blocks=sum('note_block[' in state for state in w.values()))
        for route in m.get('routes', []):
            a,b,c = route['bulb']
            route['bulb'] = (a-x,b-low[1],c-z)
        records[name] = dict(m, expected=expected)
        print(name, m['size'], len(w), m['choice'], m['notes'], flush=True)
    (out/'expected.json').write_text(json.dumps(records,ensure_ascii=False),encoding='utf-8')


def verify(out, origin, mode):
    records = json.loads((out/'expected.json').read_bytes())
    world, args = {}, []
    spacing = 1600
    for i, (name, m) in enumerate(records.items()):
        raw = structure.load_structure(str(out/f'{name}.schem'))
        assert len(raw) == m['pasted_blocks']
        shift = 96*i + 8
        x,y,z = m['lever']
        assert 'lever' in raw[x,y,z]['id']
        args.append(f'--lever={x},{y},{shift+z}')
        for (a,b,c), state in raw.items():
            assert 0 <= c+8 < 94
            world[a,b,c+shift] = structure.block_state(state)
    save_schem(world,str(out/'bench.schem'))
    driver.print_sound_report = lambda *a: None
    driver.main(['--schem',str(out/'bench.schem'),'--origin',f'{origin},64,512',
                 '--lever-repeat','2','--lever-interval',str(spacing), '--paste-mode',mode,
                 '--max-ticks',str(2*spacing+80), *args])
    data = (driver.SERVER/'result.json').read_bytes()
    (out/f'trace_{mode}.json').write_bytes(data)
    r = json.loads(data)
    events = actual_events(r['notes'])
    assert len(events) == len(r['notes'])
    for i, (name,m) in enumerate(records.items()):
        got = Counter((e['tick'],e['nbs_instrument'],e['pitch']+33) for e in events
                      if (e['pos'][2]-512)//96 == i)
        t0 = r['start_tick'] + 20 + m['lead_gt']
        score = m.pop('expected')
        assert max(t for t,_,_ in score)*2+m['lead_gt'] < spacing
        expected = Counter((t0+j*spacing+2*t, inst, key) for j in (0,1) for t,inst,key in score)
        m.update(verified_events=got.total(), missing=(expected-got).total(), extra=(got-expected).total())
        print(name, got.total(), expected.total(), 'missing', (expected-got).most_common(3),
              'extra', (got-expected).most_common(3), flush=True)
    (out/f'summary_{mode}.json').write_text(json.dumps(records,indent=2,ensure_ascii=False),encoding='utf-8')
    assert sum(m['verified_events'] for m in records.values()) == len(events)
    assert not any(m['missing'] or m['extra'] for m in records.values())
    print('OK',len(events))


if __name__ == '__main__':
    out = Path('cache/out/lr_stacked')
    if '--reuse' not in sys.argv:
        generate(out)
    verify(out, int(sys.argv[1]), sys.argv[2])
