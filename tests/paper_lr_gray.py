"""Check whether the legacy Gray comparators are necessary for music."""
import sys
from collections import Counter
from pathlib import Path

from paper_lr_banks import capture, driver, experiment
from miaunoteblock.fractal.logic.dispatch_ir import DispatchProgram, ModuleSpec, DispatchCall
from miaunoteblock.fractal.logic.dispatch_emitter import emit_dispatch_program


def run(folder):
    folder.mkdir(parents=True,exist_ok=False)
    driver.ensure_plugin()
    modules = (ModuleSpec('a',payload=((0,0,40),),duration=1),
               ModuleSpec('b',payload=((0,0,44),),duration=1))
    program = DispatchProgram(modules=modules,calls=(DispatchCall(0,'a'),DispatchCall(16,'b')))
    w,m = emit_dispatch_program(program)
    # All of the diagnostic Gray addresses are at negative Z. Music taps
    # are at positive Z. Cut the actual outputs, leaving their drivers intact.
    cuts = [p for p,s in w.items() if p[2]<0 and 'comparator[' in s]
    if len(cuts)!=sum(len(c['gray_bits']) for c in m['dispatch_cells']):
        raise ValueError('incomplete Gray readout mask')
    launches = [12,96]
    inputs = [dict(name='start',tick=t,state=i==0) for i,t in enumerate(launches)]
    expected = Counter((t+m['lead_gt']-1+offset,pitch) for t in launches
                       for offset,pitch in ((0,7),(32,11)))
    result = dict(cut=cuts)
    signatures = []
    for label in 'ABC':
        world = w.copy()
        if label=='B':
            for p in cuts:
                del world[p]
        data = capture(folder/label,world,dict(start=m['lever']),inputs,180)
        sounds = Counter((e['tick'],e['note'],e['instrument'],tuple(e['pos']))
                         for e in data['events'] if e['kind']=='note' and not e.get('cancelled'))
        signatures.append(sounds)
        result[label] = dict(events=sounds.total(),
                             exact=Counter((t,n) for t,n,i,p in sounds.elements())==expected)
        print(label,result[label],flush=True)
    result['same_after_cut'] = signatures[0]==signatures[1]
    result['restored'] = signatures[0]==signatures[2]
    experiment.dump(folder/'report.json',result)
    return int(not (result['restored'] and result['same_after_cut']
                    and all(result[k]['exact'] for k in 'ABC')))


if __name__=='__main__':
    raise SystemExit(run(Path(sys.argv[1])))
