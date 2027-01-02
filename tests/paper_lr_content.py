"""Exercise the independent content proposal on irregular, edited calls."""
import sys
from collections import Counter
from pathlib import Path

from paper_lr_banks import capture, driver, experiment
from miaunoteblock.fractal.logic.multi_lr import compile_multi


def fixture():
    score = Counter()
    for j,t in enumerate((4,29,67,112)):
        score[t,0,40] = 1
        score[t+3+j,0,45] = 2
        score[t+3+j,0,46+j] = 1
        score[t+8,0,51] = 1
        score[t+10,0,52] = 1
        if j%2:
            score[t+1,0,42] = 1
    return score


def run(folder):
    folder.mkdir(parents=True,exist_ok=False)
    score = fixture()
    world,m = compile_multi(score,[])
    launches = (200,600)
    expected,expanded = Counter(),Counter()
    for x,y,z,ticks in m['sites']:
        pitch = int(world[x,y,z].split('note=')[1].split(',')[0].split(']')[0])
        for t in ticks:
            expanded[t,0,pitch+33] += 1
            for start in launches:
                expected[start+m['sound_lead_gt']+2*t,(x,y,z),pitch] += 1
    assert expanded==score and m['content']['proposal']=='content'
    driver.ensure_plugin()
    inputs = [dict(tick=t,name='start',state=i==0) for i,t in enumerate(launches)]
    raw = capture(folder/'probe',world,dict(start=m['lever']),inputs,1000)
    actual = Counter((e['tick'],tuple(e['pos']),e['note']) for e in raw['events']
                     if e['kind']=='note' and not e.get('cancelled'))
    report = dict(expected=expected.total(),actual=actual.total(),passed=actual==expected,
                  calls=[r['starts'] for r in m['routes']],previous=m['previous_cost'],
                  content=m['content'],boxes=len(m['sites']),blocks=len(world),
                  repeaters=sum('repeater[' in s for s in world.values()),
                  missing=list((expected-actual).items()),extra=list((actual-expected).items()))
    experiment.dump(folder/'control.json',report)
    print(report)
    return int(not report['passed'])


if __name__=='__main__':
    raise SystemExit(run(Path(sys.argv[1])))
