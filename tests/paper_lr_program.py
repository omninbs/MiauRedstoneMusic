"""Run on unused terrain: python tests/paper_lr_program.py X."""
from collections import Counter
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from miaunoteblock.fractal.logic.program import compile_clip, compile_program, voice_program
from miaunoteblock.fractal.logic.lr_fit import _write_nbs
from miaunoteblock.fractal.nbs import load_song, NotePoint, Song
from miaunoteblock.fractal.render import save_schem
from simulators.paper_verify import driver
from simulators.paper_verify.oracle import actual_events


def examples():
    bank = {c: [(j, inst, 33+(i*4+j)%25) for j in range(n)]
            for i, (c, inst, n) in enumerate(zip('ABCD', (0,1,13,15), (15,16,14,18)))}
    yield 'irregular', bank, list(zip([0,16,36,56,73,95,117,136], 'ABACADBC')), None
    yield 'burst', {'X': [(0,0,40),(0,0,40),(1,3,43),(3,1,35)], 'Y': [(0,4,48)]}, [
        (0,'X'), (0,'X'), (1,'X'), (1,'Y'), (6,'X'), (13,'X'), (29,'X')], None
    for name, indices in [('Montagem_Miau',[9,1,2]), ('We Never精简',[17,32])]:
        p = Path('cache/out/lr_sample_check_04')/f'{name}_decompose.json'
        report = json.loads(p.read_text(encoding='utf-8'))
        bank, calls, origin = voice_program(report, indices)
        original = load_song(report['song'])
        actual = Counter((n.tick-origin,*n.pitch_key) for n in original.notes)
        assert Counter(score(bank,calls)) <= actual
        yield name, bank, calls, origin


def score(bank, calls):
    return sorted((t+offset, inst, key) for t, a in calls for offset, inst, key in bank[a])


def layouts():
    for name, bank, calls, offset in examples():
        w, m = compile_program(bank, calls)
        expected = score(bank, calls)
        yield name, w, dict(m, calls=calls, source_tick=offset), expected
        if offset is not None:
            p = Path('cache/out/lr_sample_check_04')/f'{name}_decompose.json'
            report = json.loads(p.read_text(encoding='utf-8'))
            song = load_song(report['song'])
            end = offset + expected[-1][0] + 1
            w, m = compile_clip(song, offset, end, report)
            source = sorted((n.tick-offset, *n.pitch_key) for n in song.notes
                            if offset <= n.tick < end)
            yield name+'_full', w, m, source


def run(origin, out):
    out.mkdir(parents=True, exist_ok=True)
    args, world, records = [], {}, {}
    spacing, launches = 620, 3
    for i, (name, w, m, expected) in enumerate(layouts()):
        assert m['notes'] == len(expected)
        notes = []
        for t, inst, key in expected:
            layer = notes[-1].layer+1 if notes and notes[-1].tick==t else 0
            notes.append(NotePoint(t,inst,key,layer=layer))
        path = str(out/f'{name}.nbs')
        _write_nbs(notes, Song(path,10,notes[-1].tick+1,False,notes), path)
        assert load_song(path).notes == notes
        records[name] = dict(m, events=expected)
        save_schem(w,str(out/f'{name}.schem'))
        shift = i*96
        for (x,y,z),state in w.items():
            assert 0 <= z < 94, (name,z)
            world[x,y,z+shift] = state
        x,y,z = m['lever']
        args.append(f'--lever={x},{y},{shift+z}')
        print(name, len(w), m['lead_gt'], m['notes'], flush=True)
    save_schem(world,str(out/'bench.schem'))
    driver.print_sound_report=lambda *args: None
    driver.main(['--schem',str(out/'bench.schem'),'--origin',f'{origin},64,512',
                 '--lever-repeat',str(launches),'--lever-interval',str(spacing),
                 '--max-ticks',str(launches*spacing+100), *args])
    raw = (driver.SERVER/'result.json').read_bytes()
    (out/'trace.json').write_bytes(raw)
    r = json.loads(raw)
    events = actual_events(r['notes'])
    assert len(events)==len(r['notes'])
    for i, (name, m) in enumerate(records.items()):
        got = Counter((e['tick'], e['nbs_instrument'], e['pitch']+33) for e in events
                      if (e['pos'][2]-512)//96 == i)
        start = r['start_tick']+20+m['lead_gt']
        source = m.pop('events')
        expected = Counter((start+launch*spacing+t*2, inst, key) for launch in range(launches)
                           for t,inst,key in source)
        m.update(verified_events=got.total(), missing=(expected-got).total(), extra=(got-expected).total())
        print(name, got.total(), expected.total(), 'missing', (expected-got).most_common(4), 'extra', (got-expected).most_common(4))
    assert sum(m['verified_events'] for m in records.values()) == len(events)
    (out/'summary.json').write_text(json.dumps(records,indent=2,ensure_ascii=False),encoding='utf-8')
    assert not any(m['missing'] or m['extra'] for m in records.values())
    print('OK',len(events))


if __name__ == '__main__':
    run(int(sys.argv[1]), Path(sys.argv[2] if len(sys.argv)>2 else 'cache/out/lr_program'))
