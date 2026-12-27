"""Paper replay for compiled variable-LR schedules.

Run serially on unused terrain: python tests/paper_variable_program.py X [out-dir]
"""
from collections import Counter
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from miaunoteblock.fractal.logic.module_plan import build_variable_module_ir
from miaunoteblock.fractal.logic.variable_ir import compile_variable_candidate
from miaunoteblock.fractal.nbs import NotePoint, Song
from miaunoteblock.fractal.render import save_schem
from simulators.paper_verify import driver
from simulators.paper_verify.oracle import actual_events


def fixture():
    # Two non-identical calls with a shared motif, a leading rest in the
    # shared section, distinct prefix/tail, duplicate tones and a dense chord.
    notes = []
    def put(t, inst, key, count=1):
        for layer in range(count):
            notes.append(NotePoint(t, inst, key, layer=layer))
    # Call A at tick 8: prefix, then shared phrase with initial silence.
    put(8, 0, 35)
    for dt, key in [(2,40),(3,41),(4,42),(5,43),(6,44),(7,45)]:
        put(8+dt, 1, key)
    put(11, 2, 49, 2)
    for inst, key in [(3,50),(4,51),(5,52),(6,53),(7,54),(8,55)]:
        put(14, inst, key)
    put(16, 0, 36)  # A-only tail
    # B at 42: corresponding shared offsets shifted by 3; separate prefix/tail.
    put(42, 0, 37)
    for dt, key in [(5,40),(6,41),(7,42),(8,43),(9,44),(10,45)]:
        put(42+dt, 1, key)
    put(50, 2, 49, 2)
    for inst, key in [(3,50),(4,51),(5,52),(6,53),(7,54),(8,55)]:
        put(51, inst, key)
    # unrelated residual and another near-neighbor event
    put(30, 10, 46)
    put(60, 11, 47)
    song = Song('variable-paper-fixture', 10, 70, False, notes)
    ir = build_variable_module_ir(song, 8, 20, 42, 14, min_shared=4)
    if ir is None:
        raise AssertionError('fixture did not produce variable candidate')
    return song, ir


def run(origin, out, paste_mode):
    song, ir = fixture()
    world, stats = compile_variable_candidate(song, ir)
    expected = Counter((n.tick, n.instrument, n.key) for n in song.notes)
    if not stats['event_count_exact'] or stats['notes'] != expected.total():
        raise AssertionError('compiler logical event check failed')
    out.mkdir(parents=True, exist_ok=True)
    schem = out / f'variable-{paste_mode}.schem'
    save_schem(world, str(schem))
    driver.print_sound_report = lambda *args: None
    driver.main(['--schem', str(schem), '--origin', f'{origin},64,512',
                 '--lever-repeat', '4', '--lever-interval', '220',
                 '--max-ticks', '1100', '--paste-mode', paste_mode,
                 f"--lever={stats['lever'][0]},{stats['lever'][1]},{stats['lever'][2]}"])
    raw = (driver.SERVER / 'result.json').read_bytes()
    (out / f'trace-{paste_mode}.json').write_bytes(raw)
    report = json.loads(raw)
    got_events = actual_events(report['notes'])
    got = Counter((e['tick'], e['nbs_instrument'], e['pitch'] + 33) for e in got_events)
    expected_replay = Counter((report['start_tick'] + 20 + stats['lead_gt'] + launch * 220 + tick * 2,
                               inst, key)
                              for launch in range(4)
                              for (tick, inst, key), count in expected.items()
                              for _ in range(count))
    summary = {'paste_mode': paste_mode, 'blocks': len(world), 'logical_events': expected.total(),
               'verified_events': got.total(), 'missing': (expected_replay-got).total(),
               'extra': (got-expected_replay).total(), 'lead_gt': stats['lead_gt'],
               'calls': ir['activations'], 'empty_branch_count': ir['empty_branch_count'],
               'source_events': expected.total(), 'physical_validation': 'Paper replay'}
    (out / f'summary-{paste_mode}.json').write_text(
        json.dumps(summary, indent=2, ensure_ascii=False), encoding='utf-8')
    print(json.dumps(summary, ensure_ascii=False))
    if summary['missing'] or summary['extra'] or got.total() != len(got_events):
        raise AssertionError(f'Paper mismatch in {paste_mode}: {(expected_replay-got).most_common(8)} / {(got-expected_replay).most_common(8)}')


if __name__ == '__main__':
    mode = sys.argv[2] if len(sys.argv) > 2 else 'silent'
    run(int(sys.argv[1]), Path(sys.argv[3] if len(sys.argv) > 3 else 'cache/out/lr_variable_paper'), mode)
