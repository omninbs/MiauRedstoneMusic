"""Intersect content-only alignments with actual physical calls and tone copies."""
from collections import Counter, defaultdict
from pathlib import Path
import hashlib
import json
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from miaunoteblock.fractal import load_song
from miaunoteblock.fractal.logic.content_lr import ContentIndex, _align_chains
from simulators.paper_verify.structure import load_structure
from report_dense_full import INSTR


def witnesses(score, jobs=8):
    """Recheck edited phrases using only ordinal hits. Union by copy, not vote."""
    voices = defaultdict(Counter)
    for p,n in score.items():
        voices[p[1]][p] = n
    pairs = Counter()
    for stream in [score,*voices.values()]:
        idx = ContentIndex(stream)
        groups = defaultdict(list)
        for pos,token in enumerate(idx.tokens):
            groups[token].append(pos)
        landmarks = sorted((h for h in groups.values() if len(h)>1),
                           key=lambda h:-len(h)*sum(n for _,n in idx.tokens[h[0]]))
        for hits in landmarks[:jobs]:
            for edited,paths,_ in _align_chains(idx,hits):
                if not edited:
                    continue
                for (_,tone,copy),path in paths.items():
                    a,b = path[-2:]
                    key = (idx.ticks[a],idx.ticks[b],*tone)
                    pairs[key] = max(pairs[key],copy+1)
    return pairs


def report(folder,audit):
    summary = json.loads((audit/'summary.json').read_bytes())
    output = {}
    for name,row in summary.items():
        info = json.loads((folder/(name+'.json')).read_bytes())
        song = load_song(info['song'],native_ticks=True)
        score = Counter((n.tick,n.instrument,n.key) for n in song.notes)
        index = ContentIndex(score)
        chord = dict(zip(index.ticks,index.tokens))
        f = folder/(name+'.schem')
        assert row['passed'] and row['sha256']==hashlib.sha256(f.read_bytes()).hexdigest()
        w = load_structure(str(f))
        aligned = witnesses(score)
        groups = defaultdict(Counter)
        for x,y,z,ts in info['meta']['sites']:
            if len(ts)<2:
                continue
            prop = w[x,y,z]['props']
            tone = INSTR.index(prop['instrument']),int(prop['note'])+33
            hits = 0
            for a,b in zip(ts,ts[1:]):
                key = a,b,*tone
                if aligned[key]:
                    aligned[key] -= 1
                    hits += 1
            kind = str([t-ts[0] for t in ts])
            groups[kind].update(boxes=1,changed_chord=int(any(chord[t]!=chord[ts[0]] for t in ts)),
                                aligned_boxes=int(hits>0),aligned_transitions=hits)
        output[name] = dict(sha256=row['sha256'],calls=groups)
        print(name,dict(groups),flush=True)
    (audit/'links.json').write_text(json.dumps(output,ensure_ascii=False,indent=2),encoding='utf8')


if __name__=='__main__':
    report(Path(sys.argv[1]),Path(sys.argv[2]))
