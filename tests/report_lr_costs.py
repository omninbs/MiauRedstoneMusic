"""Compare audited physical replay paths with the same score in standalone Compact."""
import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from miaunoteblock.fractal import generate, load_song
from miaunoteblock.fractal.generators.dense import _omit_harp_glass
from miaunoteblock.fractal.logic.copper_song import _nb
from miaunoteblock.fractal.logic.loop_schedule import execution_groups
from miaunoteblock.fractal.nbs import normalize_note_key, pynbs


def breakdown(meta, score):
    """Give each physical box one execution class and one chord class."""
    chords = defaultdict(Counter)
    for (t,i,k),n in score.items():
        chords[t][i,k] += n
    sites = meta['sites']
    counts = defaultdict(Counter)
    cursor = 0

    def account(n,role,calls=None):
        nonlocal cursor
        for x,y,z,times in sites[cursor:cursor+n]:
            if calls is not None:
                assert [t-times[0] for t in times]==[u-calls[0] for u in calls]
            kind = 'single' if len(times)==1 else (
                'equal_chords' if all(chords[t]==chords[times[0]] for t in times) else 'partial_chords')
            counts[role].update(boxes=1,events=len(times),saved=len(times)-1)
            counts[role][kind] += 1
        cursor += n

    for route in meta.get('routes',[]):
        bank = route['bank']
        if bank['layout']=='gray_program':
            for v in bank['voices']:
                account(v['boxes'],'gray_program',v['calls'])
        elif bank['layout']=='copper_tree':
            for j,v in enumerate(bank['voices']):
                role = 'gray_selector' if bank.get('gray_readers') and j<=2 else 'selector'
                for n,offsets in execution_groups(v):
                    kind = 'gray_sustain' if len(offsets)>1 else (role if j else 'clock_root')
                    account(n,kind,[t+k for t in v['calls'] for k in offsets])
        elif bank['layout'] in ('alternating','shutter'):
            account(sum(bank['voice_boxes']),bank['layout'])
        elif bank['layout']=='compact':
            calls = route['starts']
            account(bank['notes'],'fixed' if len(calls)>1 else 'residual',calls)
        else:
            raise ValueError('unclassified route '+bank['layout'])
    for bank in meta.get('banks',[]):
        stats = bank['stats']
        if stats['layout']=='LR alternating':
            account(stats['notes'],'alternate_singles')
        else:
            calls = bank['starts']
            account(stats['notes'],'fixed' if len(calls)>1 else 'residual',calls)
    assert cursor==len(sites)==sum(v['boxes'] for v in counts.values())
    assert sum(v['events'] for v in counts.values())==score.total()
    if 'content' in meta:
        for k,key in [('partial_chords','partial_chord_boxes'),('equal_chords','equal_chord_boxes')]:
            assert sum(v[k] for v in counts.values())==meta['content'][key]
    return dict(counts)


def compare(folder,audit):
    summary = json.loads((audit/'summary.json').read_bytes())
    report = {}
    for name,row in summary.items():
        info = json.loads((folder/(name+'.json')).read_bytes())
        assert row['passed'] and hashlib.sha256((folder/(name+'.schem')).read_bytes()).hexdigest()==row['sha256']
        source = Path(info['song'])
        assert hashlib.sha256(source.read_bytes()).hexdigest()==info['source_sha256']
        score = Counter((n.tick,n.instrument,normalize_note_key(n.key)[0]) for n in pynbs.read(str(source)).notes)
        assert score.total()==row['source_events']
        paths = breakdown(info['meta'],score)
        song = load_song(str(source),native_ticks=True)
        # Preview only. Retain out-of-range results as cost references, never export them.
        trial = generate(song,'dense',{'dense_strategy':'compact-only','allow_over_radius':True})
        w,m = trial.world,trial.meta
        if not w:
            report[name] = dict(paths=paths,compact_error=m['error'])
            continue
        assert m['circuit']=='dense-compact'
        assert Counter((t,w[x,y,z]) for x,y,z,ts in m['sites'] for t in ts)==Counter(
            (t,_nb((i,k))) for t,i,k in score.elements())
        boxes = sum('note_block[' in s for s in w.values())
        assert boxes==score.total()
        raw = len(w)
        omitted = _omit_harp_glass(w)
        compact = dict(boxes=boxes,blocks=raw,harp_glass=omitted,adjusted_blocks=len(w),
                       repeaters=sum('repeater[' in s for s in w.values()),volume=m['volume'],
                       radius=m['radius'],in_range=m['radius']<46,paper_verified=False)
        report[name] = dict(paths=paths,compact=compact,lr_blocks=row['blocks'],
            other_material_delta=row['blocks']-row['materials']['note_block']-(len(w)-boxes),
            saved_pct=100*(raw-row['blocks'])/raw,adjusted_saved_pct=100*(len(w)-row['blocks'])/len(w),
            lr_repeaters=row['materials']['repeater'],air_pct=100*row['air']/row['volume'])
        print(name,raw,len(w),row['blocks'],round(report[name]['adjusted_saved_pct'],2),flush=True)
    (audit/'costs.json').write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf8')


if __name__=='__main__':
    compare(Path(sys.argv[1]),Path(sys.argv[2]))
