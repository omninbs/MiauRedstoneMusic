"""Validate a non-prefix Gray truth table against independent NBS events on Paper."""
from hashlib import sha256
import json
from pathlib import Path
import sys

import pynbs
from paper_lr_acceptance import check
import report_dense_full
from miaunoteblock.fractal.logic.dispatch_ir import DispatchCall, DispatchProgram, ModuleSpec
from miaunoteblock.fractal.logic.dispatch_emitter import emit_gray_dispatch
from miaunoteblock.fractal.render import save_schem, world_bounds


def fixture(folder, masks, period=64, *, cascade=True, fork=True, shutters=False,
            chords=False, share_outputs=True):
    n = len(masks)
    starts = [period*j for j in range(n)]
    count = max(masks).bit_length()
    modules = [ModuleSpec(str(j),payload=((0,2,40+j),)) for j in range(count)]
    calls = [DispatchCall(t,str(j)) for t,mask in zip(starts,masks)
             for j in range(count) if mask>>j&1]
    if chords:
        modules = [ModuleSpec(str(j),payload=tuple((0,2,40+i) for i in range(count) if mask>>i&1))
                   for j,mask in enumerate(masks)]
        calls = [DispatchCall(t,str(j)) for j,t in enumerate(starts)]
    source = folder/f'mask{n}.nbs'
    data = pynbs.new_file(song_length=period*n,song_layers=count)
    data.layers = [pynbs.Layer(i) for i in range(count)]
    data.notes = [pynbs.Note(t,j,2,40+j) for t,mask in zip(starts,masks)
                  for j in range(count) if mask>>j&1]
    data.save(str(source))
    w,m = emit_gray_dispatch(DispatchProgram(modules,calls),period=period,cycles=n,
                             cascade=cascade,fork=fork,shutters=shutters,share_outputs=share_outputs)
    m['circuit'] = 'gray-program'
    m['expected_masks'] = masks
    target = folder/f'mask{n}_denseLR.schem'
    save_schem(w,str(target))
    info = dict(song=str(source.resolve()),source_sha256=sha256(source.read_bytes()).hexdigest(),
                notes=len(data.notes),ticks=period*n,note_blocks=len(m['sites']),blocks=len(w),
                size=world_bounds(w)['size'],volume=world_bounds(w)['volume'],
                repeaters=sum('repeater[' in s for s in w.values()),meta=m)
    target.with_suffix('.json').write_text(json.dumps(info),encoding='utf8')
    return target


def patterns(n):
    if n==4:
        return [1,2,3,0]
    if n==8:
        return [1,1,2,2,2,3,1,0]
    if n==16:
        return [1,0,3,2,0,2,2,1,0,1,3,0,1,2,0,2]
    if n==32:
        return [int((g&21) in (1,20)) | (2 if g&10==2 else 0)
                for g in (i^(i>>1) for i in range(n))]
    raise ValueError(n)


def verify(path,root):
    report_dense_full.OUT = root
    row = report_dense_full.audit(path)
    assert row['radius_at_ear']<46
    meta = json.loads(path.with_suffix('.json').read_bytes())['meta']
    bank = meta['routes'][0]['bank']
    n = bank['clock_cycles']
    assert row['passed'] and meta['expected_masks']==patterns(n)
    verify_readers(path,root,row,meta)
    (root/'summary.json').write_text(json.dumps(row,indent=2),encoding='utf8')
    return row


def verify_readers(path,root,row,meta):
    """Sample all side inputs on an independently audited single-bank program."""
    route, = meta['routes']
    bank = route['bank']
    n = bank['clock_cycles']
    assert row['passed'] and bank['layout']=='gray_program'
    assert len(bank['gray_readers'])==len(bank['gates'])==len(bank['gray_literals'])
    fork = bank.get('gray_fork')
    if fork:
        first,second,common,value = fork
        shift = bank['gray_hold'].bit_length()-1
        shared = [(bit+shift,(value>>bit)&1) for bit in range(common.bit_length())
                  if common>>bit&1]
        assert [tuple(test[2:]) for test in bank['gray_literals'][:len(shared)]]==shared
        split = route['axis']-bank['gates'][len(shared)-1][2]+1
    for mode,result in row['modes'].items():
        trace = json.loads((root/path.stem/mode/'trace.json').read_bytes())
        streams = []
        for p in bank['gray_readers']:
            label = ','.join(map(str,p))+'=COMPARATOR'
            streams.append([(int(s.split(':')[0]),int(s.endswith(':on')))
                            for s in trace['probe_trace'] if s.split(':')[1]==label])
        for action in result['actions']:
            # At each bit, sample a redstone tick before that gate's
            # output would rise, independently of earlier mask results.
            for j in range(n):
                for pos,stream,(lane,_,bit,want) in zip(bank['gates'],streams,bank['gray_literals']):
                    depth = route['axis']-pos[2]
                    arrival = route['arrival_rt']
                    # The gate is measured from the clock input conductor,
                    # four cells east of the lever on this single bank.
                    x = pos[0]-meta['lever'][0]-4
                    tick = action['tick']+2*(arrival+3+x-5+6+depth//2+j*bank['clock_period'])+2
                    if fork and lane==first and (bit,want) not in shared:
                        # The first private arm returns past the common gates
                        # via two extra lateral diodes before reaching this tap.
                        tick += 2*(split-depth+2)
                    observed = next(level for time,level in reversed(stream) if time<=tick)
                    assert observed==(((j^(j>>1))>>bit)&1)^want,(mode,bit,j,stream,tick)
        result['literal_samples'] = len(bank['gray_readers'])*n*len(result['actions'])


if __name__=='__main__':
    root,n = Path(sys.argv[1]),int(sys.argv[2])
    if '--replay' not in sys.argv:
        root.mkdir(parents=True,exist_ok=False)
        check(fixture(root,patterns(n)),root,91000+300*n)
    verify(root/f'mask{n}_denseLR.schem',root)
