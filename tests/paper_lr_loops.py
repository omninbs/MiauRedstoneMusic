"""Exercise simultaneous finite oscillators and a long quiet window after each run."""
import sys
from collections import Counter
from pathlib import Path

from paper_lr_banks import capture, driver, experiment
from miaunoteblock.fractal.logic.multi_lr import place, split_finite


def run(folder):
    folder.mkdir(parents=True,exist_ok=False)
    driver.ensure_plugin()
    score = Counter((j*p,0,40+i) for i,p in enumerate((1,2,4,6,8)) for j in range(15))
    bank,rest = split_finite(score,max_lanes=5)
    if rest:
        raise ValueError('fixture must use all five loops')
    world,m = place(score,[(bank,[0])],40,2)
    starts = (20,400)
    inputs = [dict(tick=t,name='start',state=i==0) for i,t in enumerate(starts)]
    raw = capture(folder/'loops',world,dict(start=m['lever']),inputs,780)
    want = Counter()
    for x,y,z,times in m['sites']:
        pitch = int(world[x,y,z].split('note=')[1].split(',')[0].split(']')[0])
        for t in times:
            score[t,0,pitch+33] -= 1
            for start in starts:
                want[start+m['sound_lead_gt']+2*t,(x,y,z),pitch] += 1
    if any(score.values()):
        raise ValueError('invalid oscillator site schedule')
    actual = Counter((e['tick'],tuple(e['pos']),e['note']) for e in raw['events']
                     if e['kind']=='note' and not e.get('cancelled'))
    result = dict(expected=want.total(),actual=actual.total(),sites=len(m['sites']),
                  missing=list((want-actual).items()),extra=list((actual-want).items()),
                  passed=actual==want)
    experiment.dump(folder/'report.json',result)
    print('expected',want.total(),'actual',actual.total(),'missing',(want-actual).total(),
          'extra',(actual-want).total())
    return int(actual!=want)


if __name__=='__main__':
    raise SystemExit(run(Path(sys.argv[1])))
