"""Causal check of one exported selector against both intact Paper traces."""
import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

from paper_lr_acceptance import check
from miaunoteblock.fractal.render import save_schem
from miaunoteblock.fractal.logic.loop_schedule import event_count,loops
from simulators.paper_verify.structure import block_state, load_structure


def sounds(root, stem, mode, meta):
    trace = json.loads((root/stem/mode/'trace.json').read_bytes())
    actions = trace['lever_actions']
    assert len(actions)==2 and all(a['changed'] for a in actions)
    origin = [v-b for v,b in zip(actions[0]['pos'],meta['lever'])]
    return Counter((e['tick'],tuple(u-v for u,v in zip(e['pos'],origin)),e['instrument'],e['note'])
                   for e in trace['note_events']),[a['tick'] for a in actions]


def verify_restore(path,intact,cut,restored):
    """Cross-check complete, broken and restored delayed outputs without calibration."""
    meta = json.loads(path.with_suffix('.json').read_bytes())['meta']
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    broken = json.loads((cut/'control.json').read_bytes())
    assert broken['source']==digest
    ctrl = next(b for b in meta['banks'] if b.get('clock_output')==broken['gate'])
    report = dict(source=digest,delay_rt=ctrl['clock']['delay'],modes={})
    for mode in ('silent','worldedit'):
        original,starts = sounds(intact,path.stem,mode,meta)
        recovered,actions = sounds(restored,path.stem,mode,meta)
        assert actions==starts and recovered==original
        def pulses(root):
            folder = root/path.stem/mode
            params = json.loads((folder/'params.json').read_bytes())
            if root!=cut:
                assert params['sha256']==digest
            data = json.loads((folder/'trace.json').read_bytes())
            def edges(p):
                tag = ':'+','.join(map(str,p))+'=REPEATER:on'
                return [int(s.split(':')[0]) for s in data['probe_trace'] if s.endswith(tag)]
            x,y,z = ctrl['clock_output']
            return edges(ctrl['clock_input']),edges(ctrl.get('clock_probe',(x,y,z+1)))
        incoming,outgoing = pulses(restored)
        assert len(incoming)==len(outgoing)==len(starts)==2
        assert pulses(cut)==(incoming,[])
        assert all(b-a==2*report['delay_rt'] for a,b in zip(incoming,outgoing))
        old = broken['modes'][mode]
        assert old['passed'] and old['loss']==2*ctrl['stats']['notes']*len(ctrl['starts'])
        report['modes'][mode] = dict(intact=original.total(),cut=old['actual'],
            restored=recovered.total(),launches=starts,input_gt=incoming,output_gt=outgoing,
            missing=0,extra=0,passed=True)
    (restored/'control.json').write_text(json.dumps(report,indent=2),encoding='utf8')
    return report


def run(path, intact, out, route, level, origin, delayed_lane=False, clock_index=0):
    info = json.loads(path.with_suffix('.json').read_bytes())
    meta = info['meta']
    world = {p:block_state(b) for p,b in load_structure(str(path)).items()}
    if delayed_lane:
        banks = meta['banks']
        clocked = [j for j,b in enumerate(banks) if 'clock_output' in b]
        if not 0<=clock_index<len(clocked):
            raise ValueError('select an existing delayed lane')
        idx = clocked[clock_index]
        gate = tuple(banks[idx]['clock_output'])
        start = sum(b['stats']['notes'] for b in banks[:idx])
        end = start+banks[idx]['stats']['notes']
        expected_loss = banks[idx]['stats']['notes']*len(banks[idx]['starts'])
        assert 'smooth_stone' in world.pop(gate)
    else:
        ctrl = meta['routes'][route]['bank']
        gate = tuple(ctrl['gates'][level])
        assert 'mode=subtract' in world.pop(gate)
        before = sum(r['bank'].get('notes',sum(v['boxes'] for v in r['bank'].get('voices',[])))
                     for r in meta['routes'][:route])
        start = before+sum(v['boxes'] for v in ctrl['voices'][:level+1])
        end = before+sum(v['boxes'] for v in ctrl['voices'])
        expected_loss = sum(event_count(v) for v in ctrl['voices'][level+1:])
    muted = {tuple(p[:3]) for p in meta['sites'][start:end]}
    assert expected_loss and sum(len(p[3]) for p in meta['sites'][start:end])==expected_loss
    return _check_cut(path,intact,out,origin,meta,world,gate,muted,expected_loss)


def sustain_cut(path,intact,out,origin,*,fork=False,joint=None):
    """Remove only the sustain bulb, preserving the through conductor."""
    info = json.loads(path.with_suffix('.json').read_bytes())
    meta = info['meta']
    voices = meta['routes'][0]['bank']['voices']
    if joint is not None:
        selected = [e for e in info.get('joint_edits',[]) if e['kind'] in ('rail','fork')]
        if not 0<=joint<len(selected):
            raise ValueError('select a sustain loop in the joint plan')
        control = selected[joint]
    else:
        control = info['fork_sustain' if fork else 'sustain']
    index = control['voice']
    v = voices[index]
    end = sum(b['boxes'] for b in voices[:index+1])
    entries = loops(v)
    j = next(i for i,e in enumerate(entries) if e.get('tap',info.get('sustain',{}).get('tap'))==control['tap'])
    end -= sum(e['boxes'] for e in entries[j+1:])
    e = entries[j]
    muted = {tuple(p[:3]) for p in meta['sites'][end-e['boxes']:end]}
    loss = len(v['calls'])*e['length']*len(e['offsets'])*(e['boxes']//2)
    world = {p:block_state(b) for p,b in load_structure(str(path)).items()}
    x,y,z = control['tap']
    gate = x,y-1,z
    assert 'copper_bulb' in world.pop(gate)
    return _check_cut(path,intact,out,origin,meta,world,gate,muted,loss)


def split_cut(path,intact,out,origin,*,before_fork=False,tap=None):
    """Cut the shared input, early decoder, final fork or lower trim."""
    meta=json.loads(path.with_suffix('.json').read_bytes())['meta']
    split=meta['clock']['split']
    if tap:
        assert tap in ('entry','gate')
        quarter=meta['banks'][2]['clock']
        assert quarter['quarter']
        gate=tuple(quarter[tap])
    else:
        gate=tuple(split['fork_probe' if before_fork else 'lower_probe'])
    world={p:block_state(b) for p,b in load_structure(str(path)).items()}
    block=world.pop(gate)
    assert ('mode=subtract' if tap=='gate' else 'repeater[') in block
    # Independently derive membership from the emitted bank order in
    # long_score.render. The opening and residual use independent feeds.
    banks=meta['banks']
    assert meta['density']['shared_clock'] and banks[8]['clock']['shared']
    assert [len(b['starts']) for b in banks[:9]]==[4,8,2,2,2,2,1,1,1]
    affected={0,1,4,5,6,7}
    if before_fork or tap=='entry':
        affected.add(8)
    if tap=='entry':
        affected.add(2)
    if tap=='gate':
        affected={2}
    muted=set()
    cursor=expected=0
    for j,b in enumerate(banks):
        end=cursor+b['stats']['notes']
        if j in affected:
            muted.update(tuple(p[:3]) for p in meta['sites'][cursor:end])
            expected+=b['stats']['notes']*len(b['starts'])
        cursor=end
    assert cursor==len(meta['sites'])
    return _check_cut(path,intact,out,origin,meta,world,gate,muted,expected)


def verify_split(path,intact,upper,lower,common,restored,*,quarter=None):
    """Confirm disjoint losses, preservation of the other output and restart."""
    meta=json.loads(path.with_suffix('.json').read_bytes())['meta']
    digest=hashlib.sha256(path.read_bytes()).hexdigest()
    clock=meta['clock']
    split=clock['split']
    tail=next(b for b in meta['banks'] if b.get('clock',{}).get('shared'))
    x,y,z=tail['clock_output']
    probes=[tail['clock_input'],split['fork_probe'],[x,y,z+1],split['lower_probe']]
    if quarter:
        early=meta['banks'][2]
        assert early['clock']['quarter'] and early['clock_input']==tail['clock_input']
        probes.append(early['clock_probe'])
    result=dict(source=digest,probes=probes,modes={})
    for mode in ('silent','worldedit'):
        original,starts=sounds(intact,path.stem,mode,meta)
        def state(root):
            events,actions=sounds(root,path.stem,mode,meta)
            assert actions==starts and events<=original
            folder=root/path.stem/mode
            params=json.loads((folder/'params.json').read_bytes())
            if root in (intact,restored):
                assert params['sha256']==digest
            else:
                assert json.loads((root/'control.json').read_bytes())['source']==digest
                assert params['sha256']==hashlib.sha256((root/path.name).read_bytes()).hexdigest()
            trace=json.loads((folder/'trace.json').read_bytes())
            def edges(p):
                suffix=':'+','.join(map(str,p))+'=REPEATER:on'
                return [int(s.split(':')[0]) for s in trace['probe_trace'] if s.endswith(suffix)]
            return original-events,[edges(p) for p in probes]
        _,reference=state(intact)
        assert all(len(r)==2 for r in reference)
        assert state(restored)==(Counter(),reference)
        a,up=state(upper)
        b,down=state(lower)
        both,off=state(common)
        assert a and b and not a&b and a+b==both
        feed,fork,high,low=reference[:4]
        assert up==[feed,fork,[],low]+reference[4:] and down==[feed,fork,high,[]]+reference[4:]
        assert off==[feed,[],[],[]]+reference[4:]
        result['modes'][mode]=dict(intact=reference,upper_cut=up,lower_cut=down,
            common_cut=off,restored=reference,loss=[a.total(),b.total(),both.total()],passed=True)
        if quarter:
            c,isolated=state(quarter[0])
            gate,decoder=state(quarter[1])
            all_lost,master=state(quarter[2])
            assert c and c==gate and not c&both and all_lost==c+both
            assert isolated==decoder==reference[:4]+[[]]
            assert master==[feed,[],[],[],[]]
            result['modes'][mode].update(early_cut=isolated,decoder_cut=decoder,entry_cut=master,
                                         early_loss=c.total(),entry_loss=all_lost.total())
    (restored/'split.json').write_text(json.dumps(result,indent=2),encoding='utf8')
    return result


def _check_cut(path,intact,out,origin,meta,world,gate,muted,expected_loss):
    out.mkdir(parents=True,exist_ok=False)
    modified = out/path.name
    save_schem(world,str(modified))
    modified.with_suffix('.json').write_bytes(path.with_suffix('.json').read_bytes())
    check(modified,out,origin)
    report = dict(source=hashlib.sha256(path.read_bytes()).hexdigest(),gate=gate,
                  muted_boxes=len(muted),expected_loss_per_round=expected_loss,modes={})
    for mode in ('silent','worldedit'):
        original,starts = sounds(intact,path.stem,mode,meta)
        got,actual = sounds(out,path.stem,mode,meta)
        assert starts==actual
        want = Counter({k:v for k,v in original.items() if k[1] not in muted})
        report['modes'][mode] = dict(intact=original.total(),actual=got.total(),
            loss=original.total()-got.total(),missing=(want-got).total(),extra=(got-want).total(),
            passed=want==got and original.total()-got.total()==2*expected_loss)
    print(report)
    (out/'control.json').write_text(json.dumps(report,indent=2),encoding='utf8')
    return int(not all(r['passed'] for r in report['modes'].values()))


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('path','intact','out'):
        parser.add_argument(name,type=Path)
    parser.add_argument('--route',type=int,default=0)
    parser.add_argument('--level',type=int,default=0)
    parser.add_argument('--origin',type=int,default=16000)
    parser.add_argument('--delayed-lane',action='store_true')
    parser.add_argument('--sustain',action='store_true',help='isolate the shared sustain loop')
    parser.add_argument('--fork-sustain',action='store_true',help='isolate the replayed split loop')
    parser.add_argument('--joint-loop',type=int,help='zero-based loop in the joint plan')
    parser.add_argument('--clock-index',type=int,default=0,help='zero-based delayed lane index')
    parser.add_argument('--restore',type=Path,help='verify an existing restored run against intact and cut')
    parser.add_argument('--split-cut',choices=('common','lower','entry','gate'))
    parser.add_argument('--quarter-cuts',nargs=3,type=Path,metavar=('EARLY','GATE','ENTRY'))
    parser.add_argument('--verify-split',nargs=3,type=Path,metavar=('UPPER','LOWER','COMMON'),
                        help='compare three cut runs with intact and restored (out)')
    args = parser.parse_args()
    if args.sustain or args.fork_sustain or args.joint_loop is not None:
        raise SystemExit(sustain_cut(args.path,args.intact,args.out,args.origin,
                                     fork=args.fork_sustain,joint=args.joint_loop))
    del args.sustain,args.fork_sustain,args.joint_loop
    if args.verify_split:
        print(verify_split(args.path,args.intact,*args.verify_split,args.out,quarter=args.quarter_cuts))
        raise SystemExit(0)
    if args.split_cut:
        raise SystemExit(split_cut(args.path,args.intact,args.out,args.origin,
                                   before_fork=args.split_cut=='common',
                                   tap=args.split_cut if args.split_cut in ('entry','gate') else None))
    del args.verify_split,args.split_cut,args.quarter_cuts
    restore = args.restore
    del args.restore
    if restore:
        print(verify_restore(args.path,args.intact,args.out,restore))
    else:
        raise SystemExit(run(**vars(args)))
