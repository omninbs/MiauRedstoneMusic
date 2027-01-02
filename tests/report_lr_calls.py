"""Compare wired call lists by tone and attack multiplicity across two builds."""
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

from report_lr_links import INSTR, load_structure, witnesses, load_song


def inventory(folder, name):
    info = json.loads((folder/(name+'.json')).read_bytes())
    path = folder/(name+'.schem')
    row = json.loads((folder.with_name(folder.name+'_audit')/'summary.json').read_bytes())[name]
    assert row['passed'] and row['sha256']==hashlib.sha256(path.read_bytes()).hexdigest()
    w = load_structure(str(path))
    calls = Counter()
    for x,y,z,times in info['meta']['sites']:
        props = w[x,y,z]['props']
        tone = INSTR.index(props['instrument']),int(props['note'])+33
        calls[tuple(times),tone] += 1
    assert calls.total()==row['materials']['note_block']
    return info,calls


def expand_calls(calls):
    score = Counter()
    for (times,tone),copies in calls.items():
        for t in times:
            score[t,*tone] += copies
    return score


def report(previous,current,*,check_alignment_delta=False,check_retarget=False,check_compaction=False):
    results = {}
    for path in sorted(current.glob('*_denseLR.json')):
        old,a = inventory(previous,path.stem)
        new,b = inventory(current,path.stem)
        assert old['source_sha256']==new['source_sha256']
        removed,added = a-b,b-a
        assert expand_calls(removed)==expand_calls(added)
        song = load_song(new['song'],native_ticks=True)
        score = Counter((n.tick,n.instrument,n.key) for n in song.notes)
        assert expand_calls(b)==score
        matched = witnesses(score)
        def links(calls):
            edges = Counter()
            for (times,tone),copies in calls.items():
                for p,q in zip(times,times[1:]):
                    edges[p,q,*tone] += copies
            return edges
        before,after = links(a),links(b)
        phase = new['meta'].get('phase',{})
        proof = phase.get('alignment')
        change = phase.get('retarget')
        branch = {}
        compact = phase.get('compact_aligned') if check_compaction else None
        if compact:
            assert proof and b.total()<=a.total()
            assert proof['after']>=proof['before']
            assert [v['calls'] for v in old['meta']['phase']['voices']]==[
                v['calls'] for v in phase['voices']]
            branch['compact_aligned'] = compact
            if change:
                gap = phase['new_calls'][1]
                paired = Counter({key:n for key,n in b.items() if len(key[0])==2
                                  and key[0][1]-key[0][0]==gap})
                assert (links(paired)&matched).total()==change['matched']>0
        if check_retarget and change:
            assert proof and change['before_boxes']==a.total()>b.total()
            assert change['old_calls']==old['meta']['phase']['new_calls']
            gap = phase['new_calls'][1]
            assert phase['new_calls']==[0,gap] and phase['new_calls']!=change['old_calls']
            residual = expand_calls(Counter({key:n for key,n in a.items() if len(key[0])==1}))
            votes = sum(min(n,residual[p,i,k],residual[q,i,k])
                        for (p,q,i,k),n in matched.items() if q-p==gap)
            paired = Counter({key:n for key,n in b.items() if len(key[0])==2
                              and key[0][1]-key[0][0]==gap})
            hits = (links(paired)&matched).total()
            assert votes==phase['link_votes']>0 and hits==change['matched']>0
            branch = dict(retarget=dict(calls=phase['new_calls'],votes=votes,
                                        boxes=paired.total(),matched=hits))
        # Only a direct pre-optimization baseline has the same starting
        # allocation. Arbitrary older releases remain comparable too.
        if proof and (check_alignment_delta or (check_retarget and change) or compact):
            old_hits,new_hits = before&matched,after&matched
            assert (old_hits.total(),new_hits.total())==(proof['before'],proof['after'])
            assert [list((*k,n)) for k,n in sorted((new_hits-old_hits).items())]==proof['added']
            assert [list((*k,n)) for k,n in sorted((old_hits-new_hits).items())]==proof['removed']
        results[path.stem] = dict(source_sha256=new['source_sha256'],
            previous_sha256=hashlib.sha256((previous/(path.stem+'.schem')).read_bytes()).hexdigest(),
            current_sha256=hashlib.sha256((current/(path.stem+'.schem')).read_bytes()).hexdigest(),
            removed_groups=removed.total(),added_groups=added.total(),
            affected_events=expand_calls(added).total(),saved_boxes=removed.total()-added.total(),
            new_links=(after-before).total(),lost_links=(before-after).total(),
            aligned_before=(before&matched).total(),aligned_after=(after&matched).total(),**branch)
        print(path.stem,results[path.stem])
    if not results:
        raise ValueError('no builds to compare')
    out = current.with_name(current.name+'_audit')/'calls.json'
    out.write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf8')


if __name__=='__main__':
    report(Path(sys.argv[1]),Path(sys.argv[2]),check_alignment_delta='--check-alignment-delta' in sys.argv,
           check_retarget='--check-retarget' in sys.argv,check_compaction='--check-compaction' in sys.argv)
