"""LR6 Paper verifier. Run modes serially (shared server/result.json).

python -X utf8 tests/paper_lr6.py 11072 worldedit
python -X utf8 tests/paper_lr6.py 11328 silent Crowd Montagem
python -X utf8 tests/paper_lr6.py 11584 silent --sample cache/out/lr6/tiny.json --once
"""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import islice
import json
from pathlib import Path
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from miaunoteblock.fractal.bricks import INSTRUMENT_PROPERTY
from miaunoteblock.fractal.nbs import pynbs
from miaunoteblock.fractal.render import save_schem
from simulators.paper_verify import driver, structure
from simulators.paper_verify.oracle import PAPER_INSTRUMENT_IDS

OUT = ROOT / 'cache/out/lr6'
START, STRIDE, Z = 160, 128, 512
INST = {v:k for k,v in INSTRUMENT_PROPERTY.items() if k < 16}


def diff(expected, actual):
    missing, extra = expected-actual, actual-expected
    return dict(expected=expected.total(), actual=actual.total(),
                matched=expected.total()-missing.total(), missing=missing.total(),
                extra=extra.total(), missing_examples=list(islice(missing.elements(), 2)),
                extra_examples=list(islice(extra.elements(), 2)), passed=expected == actual)


def load(path):
    m = json.loads(path.read_bytes())
    schem = path.with_suffix('.schem')
    blocks = structure.load_structure(str(schem))
    world = {p:structure.block_state(b) for p,b in blocks.items()}
    source = Path(m['source'])
    if not source.is_absolute():
        source = ROOT/source if (ROOT/source).exists() else path.parent/source
    raw = pynbs.read(str(source))
    score = Counter((n.tick,n.instrument,n.key) for n in raw.notes)
    if not score or score.total()!=m['notes'] or max(score)[0]>=m['length']:
        raise ValueError(f'{path.stem}: NBS notes/length mismatch ({score.total()}/{m["length"]})')
    lever = tuple(m['lever'])
    if not world.get(lever,'').startswith('minecraft:lever['):
        raise ValueError(f'{path.stem}: no lever at {lever}')
    for key,block in [('sites','note_block'),('bulbs','copper_bulb')]:
        found = Counter(p for p,v in world.items() if v.partition('[')[0].endswith(block))
        declared = Counter(tuple(row[:3]) for row in m[key])
        if found!=declared:
            raise ValueError(f'{path.stem}: {key} inventory: {diff(found, declared)}')
    sites = Counter()
    for x,y,z,ticks in m['sites']:
        p = x,y,z
        if not ticks or (x,y+1,z) in world:
            raise ValueError(f'{path.stem}: silent or blocked note at {p}')
        props = blocks[p]['props']
        for tick in ticks:
            sites[tick,INST[props['instrument']],33+int(props['note']),p] += 1
    expanded = Counter(row[:3] for row in sites.elements())
    if expanded != score:
        raise ValueError(f'{path.stem}: site expansion: {diff(score,expanded)}')
    lamps = Counter()
    for x,y,z,edges in m['bulbs']:
        for t,lit in edges:
            if type(t) is not int or t<0 or type(lit) is not bool:
                raise ValueError(f'{path.stem}: invalid edge {t}/{lit}')
            lamps[t,(x,y,z),lit] += 1
    reps = Counter(p for p,v in world.items() if v.startswith('minecraft:repeater['))
    m.update(sha256=sha256(schem.read_bytes()).hexdigest(), source=str(source), repeaters=reps.total())
    return world, m, score, sites, lamps, reps


def build(paths):
    bench, cases, args = {}, {}, []
    previous = None
    interval = 0
    for j,path in enumerate(paths):
        world,m,score,sites,lamps,reps = load(path)
        dz = STRIDE*j
        low, high = min(z for x,y,z in world)+dz, max(z for x,y,z in world)+dz
        if previous is not None and low <= previous+1:
            raise ValueError(f'{path.stem}: insufficient separation at z={low}')
        previous = high
        bench.update({(x,y,z+dz):v for (x,y,z),v in world.items()})
        x,y,z = m['lever']
        args.append(f'--lever={x},{y},{z+dz}')
        cases[path.stem] = m,score,sites,lamps,reps,low,high,dz
        interval = max(interval, 2*m['length']+m['sound_lead_gt'], max((t for t,p,b in lamps),default=0))
        print(path.stem, 'notes',m['notes'],'sites',len(m['sites']),'bulbs',len(m['bulbs']),'repeaters',m['repeaters'],flush=True)
    return bench,cases,args,interval+180


def check(raw,cases,origin,step,repeat):
    launches = [raw['start_tick']+START+j*step for j in range(repeat)]
    groups = defaultdict(list)
    def add(key,pos,e):
        for name,case in cases.items():
            if case[5]<=pos[2]-Z<=case[6]:
                groups[name,key].append(e)
                return
        raise ValueError(f'{key} outside bench: {pos}')
    for key in ('lever_actions','notes','note_events','repeaters','bulbs'):
        for e in raw[key]:
            add(key,e['pos'],e)
    for edge in raw['bulb_trace']:
        t,value=edge.split(':'); coords,lit=value.split('=')
        p=tuple(map(int,coords.split(',')))
        add('bulb_trace',p,(int(t),p,{'true':True,'false':False}[lit]))
    if not raw['lever_actions']:
        raise ValueError('no lever actions')
    first=raw['lever_actions'][0]['pos']
    y0=next(first[1]-case[0]['lever'][1] for case in cases.values() if case[5]<=first[2]-Z<=case[6])
    report={}
    for name,(m,score,sites,lamps,reps,low,high,dz) in cases.items():
        def local(p):
            return p[0]-origin,p[1]-y0,p[2]-Z-dz
        def rows(key):
            return groups[name,key]
        tests={}
        tests['levers']=diff(Counter((t,tuple(m['lever']),True) for t in launches),
                             Counter((a['tick'],local(a['pos']),a['changed']) for a in rows('lever_actions')))
        tests['repeaters']=diff(reps,Counter(local(r['pos']) for r in rows('repeaters')))
        tests['dead']=diff(Counter(),Counter(local(r['pos']) for r in rows('repeaters') if r['first_on']<0 or not r['state'].startswith('minecraft:repeater')))
        tests['bulb_inventory']=diff(Counter(tuple(b[:3]) for b in m['bulbs']),Counter(local(e['pos']) for e in rows('bulbs')))
        # One-shot sustain filters toggle once per start. Paired forks toggle twice.
        flips=Counter(p for t,p,lit in lamps.elements())
        tests['bulb_check']=diff(Counter((launch+t,p,lit ^ bool(j*flips[p]%2)) for j,launch in enumerate(launches) for t,p,lit in lamps.elements()),
                                 Counter((t,local(p),lit) for t,p,lit in rows('bulb_trace')))
        for key,offset in [('note_events',0),('notes',1)]:
            lead=m['sound_lead_gt']+offset
            actual=Counter((e['tick'],PAPER_INSTRUMENT_IDS.get(e['instrument'].upper(),-1),e['note']+33,local(e['pos'])) for e in rows(key))
            wanted=Counter((launch+lead+2*t,i,k,p) for launch in launches for t,i,k,p in sites.elements())
            tests[key+'_sites']=diff(wanted,actual)
            tests[key]=diff(Counter((launch+lead+2*t,i,k) for launch in launches for t,i,k in score.elements()),
                            Counter(row[:3] for row in actual.elements()))
        errors={k:raw[k] for k in ('cancelled_note_events','custom_head_events') if raw[k]}
        if raw['last_tick']<START+repeat*step:
            errors['short_capture']=raw['last_tick']
        failed={k:v for k,v in tests.items() if not v['passed']}
        passed=not (failed or errors)
        report[name]=dict(passed=passed,source=m['source'],sha256=m['sha256'],notes=m['notes'],
                          base=[origin,y0,Z+dz],launches=launches,step=step,errors=errors,checks=tests)
        print(name,'PASS' if passed else 'FAIL', 'events',tests['note_events']['matched'],
              'lamps',tests['bulb_check']['matched'],'dead',tests['dead']['extra'],flush=True)
        for key,v in list(failed.items())[:4]:
            print(' ',key,'missing',v['missing'],v['missing_examples'][:1],'extra',v['extra'],v['extra_examples'][:1])
        if errors:
            print(' ',str(errors)[:180])
    return report


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('origin',type=int)
    parser.add_argument('mode',choices=['worldedit','silent'])
    parser.add_argument('names',nargs='*')
    parser.add_argument('--only',nargs='+',default=[])
    parser.add_argument('--sample',type=Path,action='append',default=[])
    parser.add_argument('--once',action='store_true')
    parser.add_argument('--dry-run',action='store_true')
    parser.add_argument('--replay',type=Path,help='check an archived trace without Paper')
    opt=parser.parse_args(argv)
    paths=list(opt.sample)
    for name in opt.names+opt.only:
        for text in name.split(','):
            stem=Path(text).stem.removeprefix('MiauLR6_')
            paths.append(OUT/f'MiauLR6_{stem}.json')
    paths=paths or sorted(OUT.glob('MiauLR6_*.json'))
    if not paths or len({p.stem for p in paths})!=len(paths):
        parser.error('no metadata or duplicate song names')
    bench,cases,levers,step=build(paths)
    if opt.dry_run:
        return 0
    OUT.mkdir(parents=True,exist_ok=True)
    label=f'{opt.mode}_{opt.origin}'
    repeat=1 if opt.once else 2
    if opt.replay:
        data=opt.replay.read_bytes()
        label+='_replay'
    else:
        target=OUT/f'bench_{label}.schem'
        save_schem(bench,str(target))
        with patch.object(driver,'print_sound_report',lambda *a:None):
            driver.main(['--schem',str(target),'--origin',f'{opt.origin},64,{Z}',
                         '--lever-delay',str(START),'--lever-repeat',str(repeat),'--lever-interval',str(step),
                         '--max-ticks',str(START+step*repeat),'--timeout','1000','--paste-mode',opt.mode,*levers])
        data=(driver.SERVER/'result.json').read_bytes()
        (OUT/f'trace_{label}.json').write_bytes(data)
    summary=OUT/f'summary_{label}.json'
    try:
        report=check(json.loads(data),cases,opt.origin,step,repeat)
    except Exception as exc:
        summary.write_text(json.dumps(dict(passed=False,error=str(exc)[:300]),ensure_ascii=False),encoding='utf8')
        raise
    summary.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
    print(summary)
    return int(not all(m['passed'] for m in report.values()))


if __name__=='__main__':
    try:
        sys.exit(main())
    except Exception as exc:
        sys.exit(f'{type(exc).__name__}: {str(exc)[:350]}')
