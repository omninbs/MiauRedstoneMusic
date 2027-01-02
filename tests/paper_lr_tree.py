"""Paper control experiment. Two launches with independent timing and flip counts."""
import json
import sys
from collections import Counter
from pathlib import Path

from paper_lr_banks import capture, driver, experiment
from miaunoteblock.fractal.logic.multi_lr import place
from miaunoteblock.fractal.logic.branch_bank import BranchBank


def run(out, replay=False):
    starts = list(range(0,8*64,64))
    bank = BranchBank(tuple(Counter({(0,2,40+j):1}) for j in range(3)),('prefix','prefix'),True)
    w,m = place(bank.expand(starts),[(bank,starts)],40,0)
    ctrl = m['routes'][0]['bank']
    blocks,ports,inputs,expected = {},{},[],Counter()
    cases = ['intact','cut_first','cut_second','cut_feedback','restored']
    for j,cut in enumerate([None,*ctrl['gates'],ctrl['feedback'][0],None]):
        def move(p):
            return p[0]+j*48,p[1],p[2]
        ports[str(j)] = move(m['lever'])
        blocks.update({move(p):s for p,s in w.items() if p!=cut})
        for turn,launch in enumerate((20,1100)):
            inputs.append(dict(tick=launch,name=str(j),state=not turn))
            for k,(x,y,z,_) in enumerate(m['sites']):
                if j in (1,2) and k>=j:
                    continue
                for t in ([0] if j==3 else starts[:8>>k]):
                    expected[launch+m['sound_lead_gt']+2*t,move((x,y,z)),7+k] += 1
    if replay:
        raw = json.loads((out/'probe.json').read_bytes())
    else:
        out.mkdir(parents=True,exist_ok=False)
        driver.ensure_plugin()
        raw = capture(out/'probe',blocks,ports,sorted(inputs,key=lambda d:d['tick']),2200)
    got = Counter((e['tick'],tuple(e['pos']),e['note']) for e in raw['events']
                  if e['kind']=='note' and not e.get('cancelled'))
    flips = Counter(tuple(e['pos']) for e in raw['events'] if e['kind']=='change'
                    and e['before'].get('lit')!=e['after'].get('lit'))
    counts = [flips[p] for p in ctrl['bulbs']]
    restored = [flips[x+192,y,z] for x,y,z in ctrl['bulbs']]
    report = dict(expected=expected.total(),actual=got.total(),gates=ctrl['gates'],
                  feedback=ctrl['feedback'],flips=counts,restored=restored,
                  missing=list((expected-got).items()),extra=list((got-expected).items()))
    totals = Counter((p[0]+16)//48 for t,p,k in got.elements())
    report['by_case'] = dict(zip(cases,[totals[j] for j in range(5)]))
    report['passed'] = expected==got and counts==restored==[16,8,4,16,8,4,8,4]
    experiment.dump(out/'control.json',report)
    print(report)
    return int(not report['passed'])


if __name__=='__main__':
    raise SystemExit(run(Path(sys.argv[1]),'--replay' in sys.argv))
