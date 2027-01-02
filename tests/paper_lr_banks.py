"""Run synthetic generated replay banks on Paper, with an independent clock oracle."""
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from miaunoteblock.fractal.logic.multi_lr import place
from simulators.paper_lab import driver, experiment


def fixture():
    return [
        (Counter({(8, 0, 40): 1, (12, 0, 41): 1}), [0, 20, 47, 83, 126, 180]),
        (Counter({(28, 0, 42): 1}), [0, 20, 40, 60]),
        (Counter({(48, 0, 44): 1}), [0, 25]),
        (Counter({(24, 0, 45): 1}), [0]),
    ]


def score_for(modules):
    score = Counter()
    for body, starts in modules:
        for start in starts:
            for (t, i, k), n in body.items():
                score[t+start, i, k] += n
    return score


def capture(out, blocks, ports, inputs, duration):
    spec = dict(duration_gt=duration, ports=ports, inputs=inputs, probes=ports,
                regions=[], sites=sorted(blocks), dy=-55-min(y for x,y,z in blocks))
    world = {p: {'id': state} for p, state in blocks.items()}
    data = experiment.capture(spec, world, out.with_suffix('.log'), 300)
    experiment.dump(out.with_suffix('.json'), data)
    return data


def run(folder):
    folder.mkdir(parents=True, exist_ok=False)
    driver.ensure_plugin()
    modules = fixture()
    score = score_for(modules)
    launches = (20, 520)
    blocks, ports, inputs, expected = {}, {}, [], Counter()
    for index, kind in enumerate(('z_serial', 'yz_2x2')):
        w, m = place(score, modules, 40, 2, kind)
        def shift(p):
            return p[0]+index*96, p[1], p[2]
        ports[kind] = shift(m['lever'])
        blocks.update({shift(p): s for p,s in w.items()})
        for t in launches:
            inputs.append(dict(tick=t, name=kind, state=t == launches[0]))
        sites = {(int(w[x,y,z].split('note=')[1].split(',')[0].split(']')[0])+33):
                 shift((x,y,z)) for x,y,z,_ in m['sites']}
        for (tick, inst, key), n in score.items():
            for start in launches:
                expected[start+m['sound_lead_gt']+2*tick, sites[key], key-33] += n
    data = capture(folder/'banks', blocks, ports, sorted(inputs,key=lambda i:i['tick']), 1020)
    actual = Counter((e['tick'], tuple(e['pos']), e['note']) for e in data['events']
                     if e['kind']=='note' and not e.get('cancelled'))
    report = dict(expected=expected.total(), actual=actual.total(),
                  missing=list((expected-actual).items()), extra=list((actual-expected).items()))
    experiment.dump(folder/'comparison.json', report)
    print('expected',expected.total(),'actual',actual.total(),'missing',(expected-actual).total(),
          'extra',(actual-expected).total(), 'first actual',list(actual)[:3])
    return int(actual != expected)


if __name__ == '__main__':
    raise SystemExit(run(Path(sys.argv[1])))
