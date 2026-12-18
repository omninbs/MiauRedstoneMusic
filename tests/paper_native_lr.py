"""Run full native-clock songs on fresh terrain: python tests/paper_native_lr.py 7872 worldedit."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from miaunoteblock.fractal.logic.native_lr import select_native
from miaunoteblock.fractal.logic.rule90 import transitions
from miaunoteblock.fractal.render import save_schem
from simulators.paper_verify import driver, structure
from simulators.paper_verify.oracle import actual_events
from simulators.paper_verify.score20 import compare20
import pynbs

OUT = Path('cache/out/lr5')
CASES = [('Crowd','Someone_in_the_crowd',52), ('Montagem','Montagem_Miau',44),
         ('WeNever','We Never精简',50), ('Gouzhi','勾指起誓',62), ('Shimian','失眠',50)]


def canonical(state):
    name, _, props = state.partition('[')
    return name, sorted(props.rstrip(']').split(','))


def build(reuse=False):
    OUT.mkdir(exist_ok=True, parents=True)
    world, args, info = {}, [], {}
    for j,(short,ref,width) in enumerate(CASES):
        name = 'MiauLR5_'+short
        path = OUT/(name+'.schem')
        source = json.loads((Path('cache/out/lr_sample_check_04')/(ref+'_decompose.json')).read_bytes())['song']
        w, m = select_native(source)
        if not reuse:
            save_schem(w,str(path))
        raw = structure.load_structure(str(path))
        assert set(raw) == set(w) and m['radius'] < 46
        for (x,y,z),block in raw.items():
            assert abs(z) < 48
            state = structure.block_state(block)
            assert canonical(state) == canonical(w[x,y,z]), (name,x,y,z)
            world[x,y,z+96*j] = state
        x,y,z = m['lever']
        args.append(f'--lever={x},{y},{z+96*j}')
        m.update(source=source,sha256=sha256(path.read_bytes()).hexdigest(),
                 repeaters=sum('repeater[' in s for s in w.values()))
        info[name] = m
        print(name,m['length'],m['notes'],m['banks'],m['sound_lead_gt'],flush=True)
    target = OUT/'bench.schem'
    save_schem(world,str(target))
    return target,args,info


def measure(origin,mode,repeat=2,reuse=False):
    target,args,info = build(reuse)
    step = max(m['length']*2+m['sound_lead_gt'] for m in info.values()) + 180
    start = 160
    driver.print_sound_report = lambda *a:None
    driver.main(['--schem',str(target),'--origin',f'{origin},64,512',
                 '--lever-delay',str(start),'--lever-interval',str(step),'--lever-repeat',str(repeat),
                 '--max-ticks',str(start+step*repeat),'--timeout','1000','--paste-mode',mode,*args])
    label = f'{mode}_{origin}'
    data = (driver.SERVER/'result.json').read_bytes()
    (OUT/f'trace_{label}.json').write_bytes(data)
    summary = check(json.loads(data), info, origin, start, step, repeat)
    (OUT/f'summary_{label}.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf8')
    assert all(m['passed'] for m in summary.values())


def check_bulbs(trace, origin, y0, z0, launches, m):
    wanted = Counter()
    for launch in launches:
        for slot,bit,lit in transitions(2,4):
            t = launch + m['master_gt'] + 2*(slot-1)*m['period']
            wanted[f'{t}:{origin+2*bit-1},{y0},{z0+2}={str(bool(lit)).lower()}'] += 1
            if bit == 1:
                wanted[f'{t+2}:{origin-2},{y0},{z0+1}={str(bool(lit)).lower()}'] += 1
        if m['inline']:
            x,y,z=m['inline']['bulb']
            for j in range(4):
                t=launch+m['master_gt']+2*(j*m['period']+m['inline']['tap_rt'])
                wanted[f'{t}:{origin+x},{y0+y},{z0+z}={str(j%2==0).lower()}']+=1
    seen = Counter(e for e in trace if abs(int(e.split('=')[0].split(',')[-1])-z0) < 48)
    return dict(expected=wanted.total(), actual=seen.total(), matched=(wanted & seen).total(),
                missing=list(wanted-seen)[:2], extra=list(seen-wanted)[:2])


def check(r,info,origin,start,step,repeat):
    assert not r['cancelled_note_events'] and not r['custom_head_events']
    groups = defaultdict(list)
    for field in ('lever_actions','note_events','notes','repeaters'):
        for e in r[field]:
            j = (e['pos'][2]-512+48)//96
            assert 0 <= j < len(info)
            groups[j,field].append(e)
    for j,(name,m) in enumerate(info.items()):
        actions = groups[j,'lever_actions']
        launches = [a['tick'] for a in actions if a['changed']]
        assert launches == [r['start_tick']+start+i*step for i in range(repeat)]
        expected = Counter((2*n.tick,n.instrument,n.key) for n in pynbs.read(m['source']).notes)
        assert expected.total()==m['notes'] and max(expected)[0] < m['length']*2
        y0 = actions[0]['pos'][1]-m['lever'][1]
        reps = groups[j,'repeaters']
        dead = [e['pos'] for e in reps if e['first_on']<0]
        m.update(dead=len(dead),dead_examples=dead[:3],launches=launches)
        bulbs = check_bulbs(r['bulb_trace'],origin,y0,512+96*j,launches,m)
        m['bulb_check'] = bulbs
        print(name,bulbs,flush=True)
        good = len(reps)==m['repeaters'] and not dead and not bulbs['missing'] and not bulbs['extra']
        for field,offset in [('note_events',0),('notes',1)]:
            lead = m['sound_lead_gt']+offset
            observed = actual_events(groups[j,field])
            assert len(observed)==len(groups[j,field])
            got = Counter((e['tick'],e['nbs_instrument'],e['pitch']+33) for e in observed)
            report = compare20(expected,got,launches,lead)
            report['first_deltas'] = []
            for launch in launches:
                first = min((t for t,_,_ in got if launch <= t < launch+step),default=None)
                report['first_deltas'].append(None if first is None else first-launch-lead-min(expected)[0])
            report['by_bank'] = {}
            positions = defaultdict(list)
            for e in observed:
                x,y,z = e['pos']
                positions[x-origin,y-y0,z-512-96*j].append(e['tick'])
            inline={tuple(p[:3]):p[3] for p in m['inline'].get('sites',[])}
            for x,y,z,bank,beat in m['inline'].get('sites',[]):
                slots=[0,2] if bank=='A' else range(4)
                assert positions[x,y,z]==[l+lead+2*(m['loop_start']+beat+j*m['period']) for l in launches for j in slots], (name,x,y,z,positions[x,y,z])
            for bank,slots in [('Main',[0]),('A',[0,2]),('B',[1,3]),('Loop',[0,1,2,3])]:
                sites = [times for (x,y,z),times in positions.items()
                         if ('Main' if y>=m['level'] else inline.get((x,y,z),m['rows'].get(z)))==bank]
                wrong = 0
                for times in sites:
                    t0 = times[0]-launches[0]-lead
                    if (bank!='Main' and not 0<=t0-2*m['loop_start']-slots[0]*2*m['period']<2*m['period']) or times != [
                            l+lead+t0+2*(slot-slots[0])*m['period'] for l in launches for slot in slots]:
                        wrong += 1
                report['by_bank'][bank] = [len(sites),wrong]
                good &= len(sites)==m['banks'][bank] and wrong==0
            good &= not report['missing'] and not report['extra'] and report['first_deltas']==[0]*repeat
            print(name,field,report['matched'],report['missing'],report['extra'],report['first_deltas'],
                  report['by_bank'],'dead',len(dead),dead[:1],report['missing_examples'][:1],report['extra_examples'][:1],flush=True)
            m['powered_rises' if field == 'notes' else field] = report
        m['passed'] = good
    return info


if __name__=='__main__':
    measure(int(sys.argv[1]),sys.argv[2],1 if '--once' in sys.argv else 2,'--reuse' in sys.argv)
