"""Three physical implementations of the same simultaneous chord program."""
from pathlib import Path
import json
import sys

import paper_gray_program as gray
import paper_lr_shutters
import report_dense_full as report
from paper_lr_cut import load_structure
from report_lr_iteration import write_tables

MASKS = [3,5,7,9]


def verify_shutters(path,root,row,m):
    route, = m['routes']
    bank = route['bank']
    masks = m['expected_masks']
    hold = len(masks)//4
    assert masks==[v for v in MASKS for _ in range(hold)]
    assert bank['layout']=='gray_shutter' and bank['gray_hold']==hold
    assert bank['gray_codes']==[v for v in (0,1,3,2) for _ in range(hold)]
    assert m['physical_masks']==masks and m['shared_outputs']
    assert bank['controlled']==[1,2,3]
    assert len(bank['gates'])==len(bank['gray_literals'])==len(bank['gray_readers'])
    raw = load_structure(str(path))
    for mode,result in row['modes'].items():
        trace = json.loads((root/path.stem/mode/'trace.json').read_bytes())
        actions = [a['tick'] for a in result['actions']]
        delta = [v-b for v,b in zip(result['actions'][0]['pos'],m['lever'])]
        def stream(pos,block):
            label = ','.join(map(str,pos))+'='+block
            return [(int(s.split(':')[0]),s.endswith(':on'))
                    for s in trace['probe_trace'] if s.split(':')[1]==label]
        def level(events,t):
            return next(v for u,v in reversed(events) if u<=t)
        def edge(start,j):
            return start+m['lead_gt']+2*route['starts'][j]-4
        for pos,voice in zip(bank['outputs'],bank['controlled']):
            actual = stream(pos,'REPEATER')
            expected = [(edge(start,j)+dt,on) for start in actions
                        for j,mask in enumerate(masks) if not mask>>voice&1
                        for dt,on in ((0,True),(8,False))]
            assert not actual[0][1] and actual[1:]==expected,(pos,actual,expected)
        samples = 0
        for p,g,(lane,_,bit,want) in zip(bank['gray_readers'],bank['gates'],bank['gray_literals']):
            events = stream(p,'COMPARATOR')
            depth = g[2]-bank['outputs'][lane][2]-1
            for start in actions:
                for j in range(len(masks)):
                    # OR diode + piston driver take 5 rt. Sample one rt
                    # earlier, allowing for every intervening pair of cells.
                    tick = edge(start,j)-12-depth
                    value = (j//hold)&1 if bit==-1 else ((j^(j>>1))>>bit)&1
                    assert level(events,tick)==(value^want),(mode,p,j,tick,events)
                    samples += 1
        initial = {','.join(str(v+d) for v,d in zip(p,delta)):b['props']['lit']=='true'
                   for p,b in raw.items() if 'copper_bulb' in b['id']}
        state = initial.copy()
        for start,stop in zip(actions,actions[1:]+[trace['last_tick']+1]):
            changed = set()
            for item in trace['bulb_trace']:
                tick,event = item.split(':')
                if start<=int(tick)<stop:
                    key,value = event.split('=')
                    state[key] = value=='true'
                    changed.add(key)
            assert changed==initial.keys() and state==initial
        result.update(literal_samples=samples,bulbs_reset=len(initial),mute_edges_exact=True)


def run(base,replay=False,hold=1):
    masks = [v for v in MASKS for _ in range(hold)]
    rows = {}
    hashes = set()
    for j,kind in enumerate(('independent','electronic','shutter')):
        if hold>1 and j==0:
            continue
        root = base/kind
        if replay:
            path = root/f'mask{len(masks)}_denseLR.schem'
        else:
            root.mkdir(parents=True,exist_ok=False)
            path = gray.fixture(root,masks,chords=True,share_outputs=j>0,shutters=j==2)
            gray.check(path,root,123000+j*5000)
        data = json.loads(path.with_suffix('.json').read_bytes())
        assert data['meta']['expected_masks']==masks
        hashes.add(data['source_sha256'])
        report.OUT = root
        row = rows[kind] = report.audit(path)
        assert row['passed'] and row['original_passed'] and row['radius_at_ear']<46
        assert row['materials']['note_block']==(9 if j==0 else 4)
        verify = verify_shutters if j==2 else gray.verify_readers
        verify(path,root,row,data['meta'])
        (root/'summary.json').write_text(json.dumps(row,indent=2),encoding='utf8')
    assert len(hashes)==1
    if not replay:
        assert paper_lr_shutters.run(path,root,base/'cut',145000)
    cut = json.loads((base/'cut'/'control.json').read_bytes())
    assert cut['source']==row['sha256'] and cut['added_per_round']==7*hold
    assert all(v['passed'] and v['same_power'] and v['added']==14*hold for v in cut['modes'].values())
    for before in rows.keys()-{'shutter'}:
        write_tables({'AB-AC-ABC-AD':rows[before]},{'AB-AC-ABC-AD':row},base/before,before,'shutter')


if __name__=='__main__':
    run(Path(sys.argv[1]),'--replay' in sys.argv,2 if '--hold' in sys.argv else 1)
