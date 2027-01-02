"""Independently check all repeated chord strings, including implicit prefixes."""
from collections import Counter,defaultdict
from pathlib import Path
import hashlib
import json
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from miaunoteblock.fractal import load_song
from miaunoteblock.fractal.logic.content_lr import ContentIndex


def verify(score):
    index = ContentIndex(score)
    chords = defaultdict(Counter)
    for (tick,instrument,key),n in score.items():
        chords[tick][instrument,key] += n
    stream = tuple(tuple(sorted(chords[t].items())) for t in sorted(chords))
    assert stream==index.tokens
    # Extend each repeated prefix by its next complete chord. Retain every
    # starting ordinal, including overlaps. No clock, bar or cutoff enters.
    pending = [(range(len(stream)),0)]
    groups = hits = 0
    branching = set()
    while pending:
        starts,depth = pending.pop()
        children = defaultdict(list)
        for p in starts:
            if p+depth<len(stream):
                children[stream[p+depth]].append(p)
        if depth and (len(children)>1 or sum(map(len,children.values()))<len(starts)):
            branching.add((depth,tuple(starts)))
        for positions in children.values():
            if len(positions)<2:
                continue
            first = positions[0]
            assert index.locate(stream[first:first+depth+1])==positions
            pending.append((positions,depth+1))
            groups += 1
            hits += len(positions)
    intervals = {(r.depth,tuple(sorted(index.order[r.lo:r.hi]))) for r in index.repeats()}
    assert branching==intervals
    return dict(attacks=len(stream),distinct_repeats=groups,starts=hits,
                branch_intervals=len(intervals),passed=True)


def report(folder,audit):
    rows = {}
    for p in sorted(folder.glob('*_denseLR.json')):
        info = json.loads(p.read_bytes())
        assert hashlib.sha256(Path(info['song']).read_bytes()).hexdigest()==info['source_sha256']
        song = load_song(info['song'],native_ticks=True)
        score = Counter((n.tick,n.instrument,n.key) for n in song.notes)
        rows[p.stem] = dict(verify(score),source_sha256=info['source_sha256'])
        print(p.stem,rows[p.stem])
    if not rows:
        raise ValueError('no source manifests')
    (audit/'exact.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf8')


if __name__=='__main__':
    report(Path(sys.argv[1]),Path(sys.argv[2]))
