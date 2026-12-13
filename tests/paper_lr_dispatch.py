"""Run on unused terrain: python tests/paper_lr_dispatch.py 1600."""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from miaunoteblock.fractal.logic.dispatch import dispatch4
from miaunoteblock.fractal.render import save_schem
from simulators.paper_verify import driver
from simulators.paper_verify.oracle import actual_events


# name, rounds, first spacing, two-slot cycle, feedback, phrase length
CASES = [('single', 1, 24, 96, True, 4),
         ('reference_gap', 2, 24, 96, True, 4),
         ('open', 2, 24, 96, False, 4),
         ('four', 4, 9, 32, True, 8),
         ('eight', 8, 16, 32, True, 16)]


def bank(n):
    return [[(inst, 33+(pitch+j)%25) for j in range(n)]
            for pitch,inst in zip((0,4,8,12),(0,1,13,15))]


def export_examples(out):
    """Round-trip source NBS and compare the compiler with the tested layout."""
    from miaunoteblock.fractal.logic.lr_fit import _write_nbs
    from miaunoteblock.fractal.logic.physical import compile_phrase
    from miaunoteblock.fractal.nbs import NotePoint, Song, load_song

    costs = {}
    for name, rounds, gap, cycle, feedback, n in CASES:
        if not feedback or rounds == 1:
            continue
        phrases = bank(n)
        notes = [NotePoint((i//2)*cycle+(i%2)*gap+j, *tone)
                 for i in range(4*rounds) for j,tone in enumerate(phrases[i%4])]
        path = str(out/f'{name}.nbs')
        _write_nbs(notes, Song(path, 10, notes[-1].tick+1, False, notes), path)
        src = load_song(path)
        assert src.notes == notes
        blocks, stats = compile_phrase(src)
        expected, timing = dispatch4(phrases, gap=gap, cycle=cycle,
                                     rounds=rounds, feedback=True)
        assert blocks == expected and stats['lead_gt'] == timing['lead_gt']
        costs[name] = stats
    (out/'costs.json').write_text(json.dumps(costs, indent=2), encoding='utf-8')


def run(origin):
    out = Path('cache/out/lr_dispatch')
    out.mkdir(parents=True, exist_ok=True)
    args, world, records = [], {}, []
    spacing, launches = 1400, 3
    for i,(name, rounds, gap, cycle, feedback, n) in enumerate(CASES):
        w,m = dispatch4(bank(n), gap=gap, cycle=cycle, rounds=rounds, feedback=feedback)
        records.append(m)
        save_schem(w,str(out/f'{name}.schem'))
        shift = i*80
        for (x,y,z),state in w.items():
            assert -32 <= x < 48
            world[x+shift,y,z] = state
        x,y,z = m['lever']
        args.append(f'--lever={shift+x},{y},{z}')
        if feedback:
            end = shift-7-2*rounds.bit_length()
            for z in (5,6):
                args.append(f'--probe={end},0,{z}')
    save_schem(world,str(out/'bench.schem'))
    driver.main(['--schem',str(out/'bench.schem'),'--origin',f'{origin},64,512',
                 '--lever-repeat',str(launches),'--lever-interval',str(spacing),
                 '--max-ticks',str(launches*spacing+100), *args])
    raw = (driver.SERVER/'result.json').read_bytes()
    (out/'trace.json').write_bytes(raw)
    r = json.loads(raw)
    events = actual_events(r['notes'])
    assert len(events) == len(r['notes'])
    summary = {}
    for i,(name, rounds, gap, cycle, feedback, n) in enumerate(CASES):
        got = [(e['tick'], e['nbs_instrument'], e['pitch']) for e in events
               if (e['pos'][0]-origin+32)//80 == i]
        lead = 16 if feedback else 10+4*(rounds.bit_length()+1)
        assert records[i]['lead_gt']==lead
        start = r['start_tick'] + 20 + lead
        print(name, len(got), got[:2], got[-2:], 'scheduled', start, flush=True)
        # First chunk load can defer the entire first launch. Keep that offset
        # visible; never realign phrases, individual notes or later launches.
        offset = got[0][0]-start
        assert 0 <= offset < 80
        expected = []
        for launch in range(launches):
            base = start+launch*spacing+(offset if launch==0 else 0)
            for a in range(rounds*4):
                tick = base + 2*((a//2)*cycle+(a%2)*gap)
                for j,(inst,key) in enumerate(bank(n)[a%4]):
                    expected.append((tick+2*j,inst,key-33))
        assert got==expected, (name, len(got), len(expected), next(((a,b) for a,b in zip(got,expected) if a!=b),None))
        if feedback:
            end = i*80-7-2*rounds.bit_length()
            assert sum(s.endswith(f':{end},0,5=REPEATER:on') for s in r['probe_trace'])==launches
            assert sum(s.endswith(f':{end},0,6=COMPARATOR:on') for s in r['probe_trace'])==launches*(2*rounds-1)
        summary[name] = dict(records[i], verified_events=len(got), first_offset_gt=offset)
    assert len(events)==sum(m['verified_events'] for m in summary.values())
    (out/'summary.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
    print('OK', len(events))
    export_examples(out)


if __name__ == '__main__':
    run(int(sys.argv[1]))
