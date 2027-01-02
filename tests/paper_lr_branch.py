"""A/B/C experiment on the real alternating bank, including a second launch."""
import sys
from collections import Counter
from pathlib import Path

from paper_lr_banks import capture, driver, experiment
from miaunoteblock.fractal.logic.multi_lr import place, split_alternating


def fixture(empty=False):
    starts = [0,12,24,36]
    score = Counter()
    for j,t in enumerate(starts):
        score[t,0,40] += 2
        score[t+4,0,41] += 1
        if j%2 == 0:
            score[t,0,44] += 1
            score[t+2,0,45] += 1
        elif not empty:
            score[t,0,47] += 1
    bank, rest = split_alternating(score,starts)
    assert not rest
    return score, [(bank,starts)]


def run(folder):
    folder.mkdir(parents=True,exist_ok=False)
    driver.ensure_plugin()
    score, modules = fixture()
    w,m = place(score,modules,40,2)
    info = m['routes'][0]['bank']
    cut = info['gates'][0]
    times = (12,148)
    inputs = [dict(tick=t,name='start',state=i==0) for i,t in enumerate(times)]
    expected = Counter()
    for x,y,z,ticks in m['sites']:
        pitch = int(w[x,y,z].split('note=')[1].split(',')[0].split(']')[0])
        for launch in times:
            for t in ticks:
                expected[launch+m['sound_lead_gt']+2*t,(x,y,z),pitch] += 1
    if Counter((t,0,int(w[x,y,z].split('note=')[1].split(',')[0].split(']')[0])+33)
               for x,y,z,ticks in m['sites'] for t in ticks)!=score:
        raise ValueError('bad event schedule')
    report = dict(cut=cut, bulbs=info['bulbs'])
    for label in 'ABC':
        world = w.copy()
        if label=='B':
            del world[cut]
        raw = capture(folder/label,world,dict(start=m['lever']),inputs,282)
        got = Counter((e['tick'],tuple(e['pos']),e['note']) for e in raw['events']
                      if e['kind']=='note' and not e.get('cancelled'))
        want = Counter({k:v for k,v in expected.items() if label!='B' or k[2]+33 not in (44,45)})
        flips = [sum(e['kind']=='change' and tuple(e['pos'])==p and
                     e['before']['lit']!=e['after']['lit'] for e in raw['events']) for p in info['bulbs']]
        report[label] = dict(expected=want.total(),actual=got.total(),flips=flips,
                             missing=list((want-got).items()),extra=list((got-want).items()),
                             passed=want==got and flips==[8,8])
        experiment.dump(folder/'report.json',report)
        print(label, want.total(),got.total(),flips,report[label]['passed'],flush=True)
    return int(not all(report[label]['passed'] for label in 'ABC'))


if __name__=='__main__':
    raise SystemExit(run(Path(sys.argv[1])))
