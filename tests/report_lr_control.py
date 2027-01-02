"""Validate the control probes independently of site and instrument checks."""
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from miaunoteblock.fractal.logic.loop_schedule import event_count


def read(path):
    return json.loads(path.read_bytes())


def verify_quarter(clock,main,trace,incoming,outgoing):
    """Check every cycle, including the second falling edge of the lower bit."""
    assert clock['cycles']==main['cycles']==32 and clock['period']==main['period']
    period=clock['period']
    assert clock['coarse_rt']==8*period
    assert clock['trim_cells']<=clock['fine_rt']<=4*clock['trim_cells']
    assert clock['fixed_rt']+clock['coarse_rt']+clock['fine_rt']==clock['delay']
    def edges(pos,kind='COMPARATOR'):
        suffix=','.join(map(str,pos))+'='+kind
        return [(int(t),item.endswith(':on')) for s in trace['probe_trace']
                for t,item in [s.split(':',1)] if int(t)>=incoming[0] and item in (suffix,suffix+':on')]
    def rising(name):
        return [t for t,on in edges(clock[name],'REPEATER') if on]
    # One initial input, then exactly 31 feedback pulses. The two
    # comparator reads follow the corresponding ripple bits by 1 rt.
    entry=rising('entry')
    # After entry, 1 rt to the counter, 9 rt to shape the pulse and
    # 16 rt to reach the output, in addition to coarse and fine delay.
    assert entry==[t+2*(clock['fixed_rt']-26) for t in incoming]
    ticks=rising('counter')
    assert ticks==[t+2+2*j*period for t in entry for j in range(32)]
    for bit,pos in enumerate(clock['readers'],3):
        assert edges(pos)==[(t+2*(bit+1),((j>>bit)&1)==0) for j,t in enumerate(ticks)
                            if j%(1<<bit)==0]
    opening=ticks[8::32]
    assert edges(clock['gate'])==[(t+10+dt,on) for t in opening
                                   for dt,on in ((0,True),(16*period,False))]
    assert edges(clock['pulse'])==[(t+18+dt,on) for t in opening
                                    for dt,on in ((0,True),(8,False))]
    first=rising('first_diode')
    assert first==[t+18+2*min(4,clock['fine_rt']-clock['trim_cells']+1) for t in opening]
    assert outgoing==[t+18+2*(clock['fine_rt']+16) for t in opening]
    return dict(input_gt=incoming,entry_gt=entry,counter_gt=ticks,quarter_gt=opening,
                gate_gt=edges(clock['gate']),pulse_gt=edges(clock['pulse']),
                trim_gt=first,output_gt=outgoing,delay_rt=clock['delay'])


def controls(folder, output):
    summary = read(output/'summary.json')
    report = {}
    for song,d in summary.items():
        info = read(folder/(song+'.json'))
        meta = info['meta']
        assert d['passed'] and d['sha256']==hashlib.sha256((folder/(song+'.schem')).read_bytes()).hexdigest()
        counts = Counter(len(p[3]) for p in meta['sites'])
        total = d['source_events']
        boxes = counts.total()
        assert boxes==d['materials']['note_block'] and sum(n*u for u,n in counts.items())==total
        data = report[song] = dict(source_sha256=info['source_sha256'],sha256=d['sha256'],
            events=total,note_blocks=boxes,uses=dict(counts),max_uses=max(counts),
            coverage_pct=100*(total-counts[1])/total,saved_pct=100*(total-boxes)/total,
            reused_box_pct=100*(boxes-counts[1])/boxes,mean_uses=total/boxes,
            non_note_blocks=d['blocks']-boxes,clock=meta.get('clock'),content=meta.get('content'),
            delayed_lanes=[b for b in meta.get('banks',[]) if 'clock_output' in b],
            before_repack=meta.get('before_repack'),
            joint_allocation=meta.get('joint_allocation'),before_sparse_clock=meta.get('before_sparse_clock'),
            modes={},routes=[],phase=meta.get('phase'))
        if meta.get('before_late_fork'):
            old = meta['before_late_fork']
            assert boxes<=old['boxes'] and d['materials']['repeater']<=old['repeaters']
            assert d['blocks']-boxes<=old['blocks']-old['boxes']
            assert d['air']<=old['volume']-old['blocks'] and d['radius_at_ear']<46
            offset = 0
            for bank in meta['banks']:
                stats = bank['stats']
                end = offset+stats['notes']
                if 'fork_tick' in stats:
                    sites = meta['sites'][offset:end]
                    source = stats['fork_tick']
                    assert bank['starts']==[0] and stats['shared_rt']==source+bank['delay']
                    assert sum(ts[0]<=source for *_,ts in sites)==stats['pickup_boxes']
                    branch = [ts[0] for x,y,z,ts in sites if z<meta['lever'][2]]
                    assert min(branch)>source+2
                    data['late_fork'] = dict(before=old,shared_rt=stats['shared_rt'],
                        source=source,shared_notes=stats['pickup_boxes'],branch_notes=len(branch))
                offset = end
            assert offset==boxes and 'late_fork' in data
        if data['phase']:
            phase = data['phase']
            before = phase['before']
            assert boxes<=before['boxes'] and d['materials']['repeater']<=before['repeaters']
            assert d['blocks']-boxes<=before['blocks']-before['boxes']
            assert d['air']<=before['volume']-before['blocks'] and d['radius_at_ear']<46
            usage = Counter()
            for v in phase['voices']:
                usage[len(v['calls'])] += v['boxes']
            assert usage==counts
            if 'deck_before' in phase:
                old = phase['deck_before']
                assert boxes<=old['boxes'] and d['materials']['repeater']<=old['repeaters']
                assert d['blocks']-boxes<=old['blocks']-old['boxes']
                assert d['air']<=old['volume']-old['blocks']
            limits = [(k,i,t) for k in ('gray_leaf','early_fan')
                      for i,t in phase.get(k+'_limit',{}).items()]
            for kind,index,limit in limits:
                voice = phase['voices'][int(index)]
                calls = voice['calls']
                loads = Counter(ts[0] for x,y,z,ts in meta['sites']
                                if [t-ts[0] for t in ts]==calls)
                assert loads.total()==voice['boxes']
                capacity = 3*((max(loads.values())+2)//3)
                assert max((n for t,n in loads.items() if t>limit),default=0)<=capacity-3
                if kind=='early_fan':
                    assert capacity==6 and limit<phase.get('fan_periods',1)*calls[1]
                data[kind] = dict(calls=calls,limit=limit,capacity=capacity,
                    last_outer=max(t for t,n in loads.items() if n>capacity-3),last=max(loads))
        if data['joint_allocation']:
            joint = data['joint_allocation']
            before = joint['before']
            assert before['boxes']-boxes==joint['saved_boxes']>=0
            assert d['blocks']-boxes<=before['blocks']-before['boxes']
            assert d['materials']['repeater']<=before['repeaters']
            assert d['air']<=before['volume']-before['blocks']
            assert d['radius_at_ear']<=before['radius']
            usage = Counter()
            for v in joint['voices']:
                assert v['before']-v['removed']+v['added']==v['after']
                usage[len(v['calls'])] += v['after']
            assert usage==counts
        for i,r in enumerate(meta.get('routes',[])):
            b = r['bank']
            if b['layout']!='copper_tree':
                continue
            voices = [dict(calls=v['calls'],boxes=v['boxes'],events=event_count(v))
                      for v in b['voices']]
            data['routes'].append(dict(route=i,selectors=b['selectors'],voices=voices,
                                       gates=b['gates'],period=b['clock_period']))
        for mode,result in d['modes'].items():
            path = output/song/mode
            trace = read(path/'trace.json')
            params = read(path/'params.json')
            for rd in result['rounds']:
                assert {int(k):n for k,n in rd['uses_histogram'].items()}==counts
            flips = Counter(s.split(':',1)[1].split('=')[0] for s in trace['bulb_trace'])
            def key(pos):
                return ','.join(map(str,pos))
            flip_counts = [flips[key(b['pos'])] for b in trace['bulbs']]
            dead = sum(r['first_on']<0 for r in trace['repeaters'])
            active_end = sum(r['last_powered'] for r in trace['repeaters'])
            # Preserve missing metadata in older captures. The first lever
            # tick is observed, but does not itself measure paste duration.
            checks = data['modes'][mode] = dict(warmup_gt=params.get('warmup_gt'),origin=params['origin'],
                inactive_repeaters=dead,powered_at_end=active_end,bulb_flips=flip_counts,gate_pulses=[])
            assert len(trace['repeaters'])==d['materials']['repeater'] and not dead and not active_end
            assert all(n and n%2==0 for n in flip_counts)
            start,end = [act['tick'] for act in result['actions']]
            if data['delayed_lanes']:
                offset = [v-b for v,b in zip(result['actions'][0]['pos'],meta['lever'])]
                predicted = Counter()
                for x,y,z,edges in meta['bulbs']:
                    pos = key([x+offset[0],y+offset[1],z+offset[2]])
                    for launch in (start,end):
                        for dt,lit in edges:
                            predicted[f'{launch+dt}:{pos}={str(lit).lower()}'] += 1
                assert predicted==Counter(trace['bulb_trace'])
                checks['verified_bulb_edges'] = predicted.total()
                checks['delays'] = []
                def pulses(pos):
                    suffix = ':'+key(pos)+'=REPEATER:on'
                    return [int(s.split(':')[0]) for s in trace['probe_trace'] if s.endswith(suffix)]
                for lane in data['delayed_lanes']:
                    x,y,z = lane['clock_output']
                    incoming = pulses(lane['clock_input'])
                    outgoing = pulses(lane.get('clock_probe',(x,y,z+1)))
                    delay = lane['clock']['delay']
                    assert len(incoming)==2 and incoming[1]-incoming[0]==end-start
                    assert outgoing==[t+2*delay for t in incoming]
                    checks['delays'].append(dict(input_gt=incoming,output_gt=outgoing,delay_rt=delay))
                    clock=lane['clock']
                    if clock.get('quarter'):
                        checks['quarter_clock']=verify_quarter(clock,data['clock'],trace,incoming,outgoing)
                        continue
                    if 'fine_rt' in clock:
                        assert 0<=clock['fine_rt']<=54
                        assert clock['coarse_rt']==(clock['cycles']-1)*clock['period']
                        core=clock['fixed_rt']+clock['coarse_rt']+clock['fine_rt']
                        assert core==clock.get('core_rt',delay)
                    if clock.get('shared'):
                        assert data['clock']['delay']==core
                        split=data['clock']['split']
                        fork=pulses(split['fork_probe'])
                        lower=pulses(split['lower_probe'])
                        assert fork==[t+2*(core+split['delta_rt']-1) for t in incoming]
                        assert lower==[t+2*split['lower_rt'] for t in fork]
                        assert outgoing==[t+2*(split['upper_rt']+1) for t in fork]
                        checks['shared_clock']=dict(fork_gt=fork,lower_gt=lower,upper_gt=outgoing,
                            input_gt=incoming,lower_rt=(lower[0]-incoming[0])//2,upper_rt=delay)
            for r in data['routes']:
                bank = meta['routes'][r['route']]['bank']
                if bank.get('gray_readers'):
                    # Sample the actual side inputs 1 rt before the last
                    # subtract comparator rises, including masked calls.
                    def edges(pos):
                        prefix = key(pos)+'=COMPARATOR'
                        return [(int(s.split(':')[0]),s.endswith(':on')) for s in trace['probe_trace']
                                if s.split(':',1)[1].split(':')[0]==prefix]
                    readers = [edges(p) for p in bank['gray_readers']]
                    # Include the recorded initial level. Each bit changes
                    # twice per launch, without startup or reset glitches.
                    assert [[on for t,on in stream] for stream in readers]==[
                        [True,False,True,False,True],[False,True,False,True,False]]
                    assert all(start<=stream[1][0]<stream[2][0]<end<=stream[3][0]
                               for stream in readers)
                    first = next(t for t,on in edges(bank['gates'][1]) if on)-2-start
                    calls = r['voices'][0]['calls']
                    addresses = []
                    for launch in (start,end):
                        cycle = []
                        for u in calls:
                            sample = launch+first+2*u
                            a,b = [next(on for t,on in reversed(stream) if t<=sample)
                                   for stream in readers]
                            cycle.append(2*int(a)+int(b))
                        assert cycle==bank['gray_codes']
                        ordinals = [4*i//len(calls) for i in range(len(calls))]
                        assert cycle==[i^(i>>1) for i in ordinals]
                        for terms,voice in zip(bank.get('gray_terms',[]),r['voices']):
                            assert [u for u,c in zip(calls,cycle)
                                    if any(c&mask==value for mask,value in terms)]==voice['calls']
                        assert [u for u,c in zip(calls,cycle) if c<2]==r['voices'][1]['calls']
                        assert [u for u,c in zip(calls,cycle) if c==0]==r['voices'][2]['calls']
                        assert all((a^b) in (0,1,2) for a,b in zip(cycle,cycle[1:]+cycle[:1]))
                        addresses.append(cycle)
                    checks.setdefault('gray',[]).append(dict(readers=bank['gray_readers'],
                        codes=addresses,first_sample_gt=first,transitions=readers))
                for p,child in zip(r['gates'],r['voices'][1:]):
                    ticks = [int(s.split(':')[0]) for s in trace['probe_trace']
                             if s.endswith(':'+key(p)+'=COMPARATOR:on')]
                    a = [t-start for t in ticks if t<end]
                    b = [t-end for t in ticks if t>=end]
                    assert a==b and len(a)==len(child['calls'])
                    assert [t-a[0] for t in a]==[2*u for u in child['calls']]
                    checks['gate_pulses'].append(dict(gate=p,relative_gt=a))
        print(song,boxes,counts[1],*[round(data[k],3) for k in
              ('coverage_pct','saved_pct','reused_box_pct','mean_uses')])
    (output/'controls.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')


if __name__=='__main__':
    controls(Path(sys.argv[1]),Path(sys.argv[2]))
