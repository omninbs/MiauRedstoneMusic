"""Run with unused terrain: python tests/paper_phase20.py 6400 worldedit."""
from collections import Counter
from pathlib import Path
import hashlib
import json
import sys

import pynbs
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from miaunoteblock.fractal.logic.phase20 import compile20, read_events
from miaunoteblock.fractal.render import save_schem
from simulators.paper_verify import driver, structure
from simulators.paper_verify.oracle import actual_events
from simulators.paper_verify.score20 import compare20, expected20, source_loss

CASES = [
    ('Crowd','Someone_in_the_crowd',0,None,54,10),
    ('Montagem','Montagem_Miau',0,None,46,None),
    ('WeNever','We Never精简',1722,1968,32,8),
    ('Gouzhi','勾指起誓',1416,1824,32,None),
    ('Shimian','失眠',960,1344,26,None),
    ('Intro',None,0,None,20,None),
]
OUT = Path('cache/out/lr20')


def prepare():
    OUT.mkdir(parents=True,exist_ok=True)
    meta = {}
    for short,ref,start,stop,width,lag in CASES:
        if ref:
            source = json.loads((Path('cache/out/lr_sample_check_04')/f'{ref}_decompose.json').read_bytes())['song']
        else:
            source = str(OUT/'Intro.nbs')
            score = pynbs.new_file(tempo=20)
            score.layers = [pynbs.Layer(0)]
            score.notes = [pynbs.Note(t,0,0,33+t) for t in range(5,24)]
            score.save(source)
        events = read_events(source,start,stop)
        assert Counter(events) == expected20(source,start,stop)
        w,m = compile20(events,width=width,lags={1:(lag,)} if lag else None)
        name = 'Miau20_'+short
        f = OUT/f'{name}.schem'
        save_schem(w,str(f))
        m.update(source=source,start=start,stop=stop,loss=source_loss(source,start,stop),
                 sha256=hashlib.sha256(f.read_bytes()).hexdigest())
        print(name,m['size'],m['radius'],m['sound_lead_gt'],events[0],flush=True)
        assert m['radius'] < 46 and not m['loss']['tps20']['merged_onsets']
        meta[name] = m
    (OUT/'layouts.json').write_text(json.dumps(meta,indent=2,ensure_ascii=False), encoding='utf-8')


def run(origin, mode, realtime=False):
    records = json.loads((OUT/'layouts.json').read_bytes())
    args,world = [],{}
    spacing = 1561
    for j,(name,m) in enumerate(records.items()):
        f = OUT/f'{name}.schem'
        assert hashlib.sha256(f.read_bytes()).hexdigest() == m['sha256']
        raw = structure.load_structure(str(f))
        x,y,z = m['lever']
        assert len(raw) == m['blocks'] and 'lever' in raw[x,y,z]['id']
        args.append(f'--lever={x},{y},{z+128*j}')
        for (a,b,c),block in raw.items():
            assert -62 < c < 62
            world[a,b,c+128*j] = structure.block_state(block)
    save_schem(world,str(OUT/'bench.schem'))
    driver.print_sound_report = lambda *a: None
    driver.main(['--schem',str(OUT/'bench.schem'),'--origin',f'{origin},64,512',
                 '--lever-delay','120','--lever-repeat','2','--lever-interval',str(spacing),
                 '--max-ticks',str(2*spacing+180),'--paste-mode',mode,*args,
                 *(['--no-sprint','--timeout','450'] if realtime else [])])
    data = (driver.SERVER/'result.json').read_bytes()
    label = f'{mode}_{origin}'
    (OUT/f'trace_{label}.json').write_bytes(data)
    r = json.loads(data)
    assert not r['cancelled_note_events'] and not r['custom_head_events']
    def index(e):
        return (e['pos'][2]-512+64)//128
    assert all(0 <= index(e) < len(records) for key in ('lever_actions','notes','note_events') for e in r[key])
    for j,(name,m) in enumerate(records.items()):
        actions = [e for e in r['lever_actions'] if index(e)==j]
        launches = [a['tick'] for a in actions if a['changed']]
        assert launches == [r['start_tick']+120+k*spacing for k in range(2)]
        expected = expected20(m['source'],m['start'],m['stop'])
        assert max(t for t,_,_ in expected)+m['lead_gt'] < spacing
        for key,lead in [('note_events',m['sound_lead_gt']),('notes',m['lead_gt'])]:
            observed = [e for e in r[key] if index(e)==j]
            events = actual_events(observed)
            assert len(events)==len(observed)
            actual = Counter((e['tick'],e['nbs_instrument'],e['pitch']+33) for e in events)
            report = compare20(expected,actual,launches,lead)
            report['starts'] = launches
            report['first_deltas'] = []
            for tick in launches:
                first = min((t for t,_,_ in actual if tick <= t < tick+spacing),default=None)
                report['first_deltas'].append(None if first is None else first-tick-lead-min(expected)[0])
            m[key] = report
            print(name,key,report['matched'],report['missing'],report['extra'],report['first_deltas'],
                  report['missing_examples'][:1], report['extra_examples'][:1],flush=True)
    (OUT/f'summary_{label}.json').write_text(json.dumps(records,indent=2,ensure_ascii=False),encoding='utf-8')
    assert all(not m[k]['missing'] and not m[k]['extra'] and m[k]['first_deltas']==[0,0]
               for m in records.values() for k in ('note_events','notes'))
    print('OK',label,len(r['note_events']))


if __name__=='__main__':
    if '--reuse' not in sys.argv:
        prepare()
    run(int(sys.argv[1]),sys.argv[2],'--realtime' in sys.argv)
