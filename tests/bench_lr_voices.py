"""python tests/bench_lr_voices.py 旧分解目录 新输出目录。仅处理旧报告选定的歌曲。"""
import json
import sys
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from miaunoteblock.fractal.logic import analyze_lr, optimize_song, replay_lr
from miaunoteblock.fractal.nbs import load_song


def slots(song):
    return Counter((n.tick, (*n.tone, n.layer)) for n in song.notes)


def verify(song, report):
    kept = load_song(report['optimized_nbs'])
    assert slots(replay_lr(kept, report)) == slots(song)
    base = slots(kept)
    changed = 0
    for level in reversed([report, *report.get('nested', [])]):
        base, count = expand_one(base, level)
        changed += count
    assert base == slots(song)
    assert len(kept.notes) + report['saved_notes'] == len(song.notes)
    return changed


def expand_one(base, report):
    cols = [[] for _ in range(report['ticks'])]
    for t, tone in base.elements():
        cols[t].append(tone)
    played = base.copy()
    changed = 0
    for v in report['voices']:
        a, *starts = v['activation_ticks']
        needed = Counter((a + off, tuple(n)) for off, n, _ in v['events'])
        assert needed <= base
        for off, note, layers in v['events']:
            for b, layer in zip(starts, layers, strict=True):
                played[b + off, (*note[:-1], layer)] += 1
                changed += int(note[-1] != layer)
    for b in report['branches']:
        for t in b['activation_ticks'][1:]:
            for k in b['shared_offsets']:
                played.update((t+k, tone) for tone in cols[b['a']+k])
            for region in b['regions']:
                for row in region['rows']:
                    k = row['offset']
                    assert Counter(cols[b['a']+k]) == Counter(map(tuple, row['shared'] + row['a_only']))
                    played.update((t+k, tuple(tone)) for tone in row['shared'])
    for loop in report['loops']:
        tone = (*loop['tone'], loop['velocity'], loop['panning'], loop['layer'])
        assert base[loop['start'], tone]
        played.update((loop['start']+k, tone) for k in range(1, loop['notes']))
    for t, src, velocity, layer in report.get('metadata_patches', []):
        played[t, tuple(src)] -= 1
        played[t, (src[0], src[1], velocity, src[3], layer)] += 1
        changed += int(src[-1] != layer)
    assert played.total() == report['notes'] and played >= base
    return +played, changed


def run(old, out):
    files = sorted(old.glob('*_decompose.json'))
    assert files
    out.mkdir(exist_ok=False)
    rows = []
    for p in files:
        prev = json.loads(p.read_text(encoding='utf8'))
        s = load_song(prev['source'])
        assert len(s.notes) == prev['notes']
        if 'voices' not in prev:
            assert analyze_lr(s, cross_layer=False)['saved_notes'] == prev['saved_notes']
        start = time.perf_counter()
        paths = optimize_song(s.path, str(out))
        elapsed = time.perf_counter() - start
        r = json.loads(Path(paths['decompose_json']).read_text(encoding='utf8'))
        changed = verify(s, r)
        row = dict(name=Path(s.path).name, previous=prev['saved_notes'],
                   changed_layer=changed, verified=True, seconds=round(elapsed, 3),
                   levels=[r['level_saved_notes']] + [v['saved_notes'] for v in r['nested']],
                   **{k:r[k] for k in ('notes','saved_notes','voice_plans','saved_voice_notes','saved_ratio')})
        print(row)
        rows.append(row)
    (out/'summary.json').write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding='utf8')


if __name__ == '__main__':
    run(Path(sys.argv[1]), Path(sys.argv[2]))
