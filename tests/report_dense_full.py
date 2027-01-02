"""Independent NBT inventory and absolute Paper replay checks."""
from collections import Counter
from pathlib import Path
import hashlib, json, math, os, sys
import nbtlib
import pynbs
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from simulators.paper_verify.structure import load_structure
from simulators.paper_verify.oracle import PAPER_INSTRUMENT_IDS
from miaunoteblock.fractal.nbs import load_song, normalize_note_key

INSTR = 'harp bass basedrum snare hat guitar flute bell chime xylophone iron_xylophone cow_bell didgeridoo bit banjo pling'.split()
OUT = Path(os.environ.get('DENSE_FULL_OUT','cache/out/dense_full/v2'))


def audit(f):
    root=OUT/f.stem
    meta=json.loads(f.with_suffix('.json').read_text(encoding='utf-8-sig'));m=meta['meta']
    song=load_song(meta['song'],native_ticks=True)
    raw_song=pynbs.read(meta['song'])
    original=Counter((2*int(n.tick),int(n.instrument),int(n.key)) for n in raw_song.notes)
    expected=Counter((2*int(n.tick),int(n.instrument),int(normalize_note_key(int(n.key))[0])) for n in raw_song.notes);n=expected.total()
    if 'source_sha256' in meta and hashlib.sha256(Path(meta['song']).read_bytes()).hexdigest()!=meta['source_sha256']:
        raise ValueError('source hash mismatch')
    world=load_structure(str(f));tags=nbtlib.load(f)
    for state in tags['Palette']:
        if '[' in state:
            keys = [p.split('=')[0] for p in state.split('[',1)[1].rstrip(']').split(',')]
            if len(keys)!=len(set(keys)):
                raise ValueError(f'duplicate block property in {state}')
    size=[int(tags[k]) for k in ('Width','Height','Length')];volume=math.prod(size)
    materials=Counter(b['id'] for b in world.values());total=materials.total();boxes=materials['note_block']
    assert (size,volume,total,boxes,materials['repeater'],n)==tuple(meta[k] for k in ('size','volume','blocks','note_blocks','repeaters','notes'))
    sites={p:(INSTR.index(b['props']['instrument']),int(b['props']['note'])) for p,b in world.items() if b['id']=='note_block'}
    mid=[(min(a)+max(a))/2 for a in zip(*sites)];pct=lambda x,y:round(100*x/y,4)
    digest=hashlib.sha256(f.read_bytes()).hexdigest();lead=m.get('lead_gt')
    if m.get('sound_lead_gt') is not None:
        if lead is not None and lead != m['sound_lead_gt']+1:
            raise ValueError('inconsistent predicted power and sound delays')
        lead=m['sound_lead_gt']+1
    ear=m.get('ear',mid)
    report=dict(sha256=digest,layout=m['circuit'],source_events=n,ticks=song.length,tempo=song.tempo,
        warnings=song.warnings,folded_events=(original-expected).total(),
        ear=ear,radius_at_ear=max(math.dist(ear,p) for p in sites),
        lead_gt=lead,lever_block=world[tuple(m['lever'])]['id'],size=size,volume=volume,
        air=volume-total,blocks=total,materials=materials,other=total-boxes-materials['repeater'],
        saved_pct=pct(n-boxes,n),fill_pct=pct(total,volume),box_density_pct=pct(boxes,volume),box_share_pct=pct(boxes,total),
        note_bbox_center=mid,radius_at_center=round(max(math.dist(mid,p) for p in sites),2),
        radius_lower_bound=max((max(a)-min(a))/2 for a in zip(*sites)),modes={})
    reference=None
    if m.get('sites') and lead is not None:
        reference=Counter((lead-1+2*t,sites[x,y,z][0],sites[x,y,z][1]+33,(x,y,z)) for x,y,z,times in m['sites'] for t in times)
        assert reference.total()==n
    for mode in ('silent','worldedit'):
        folder=root/mode;params=json.loads((folder/'params.json').read_bytes())
        assert digest==params['sha256'] and mode==params['mode']
        raw=json.loads((folder/'trace.json').read_bytes());actions=raw['lever_actions']
        starts=[a['tick'] for a in actions if a['changed']]
        origin=[a-b for a,b in zip(actions[0]['pos'],m['lever'])]
        def events(channel):
            return Counter((e['tick'],PAPER_INSTRUMENT_IDS[e['instrument']],e['note']+33,tuple(x-y for x,y in zip(e['pos'],origin))) for e in raw[channel])
        sounds=events('note_events');power=events('notes')
        valid=(len(starts)==len(actions)==2 and starts[1]-starts[0]==params['interval']
               and lead is not None and report['lever_block']=='lever'
               and all(a['pos']==actions[0]['pos'] and a['before']!=a['after']
                       and a['after']==a['requested'] for a in actions)
               and actions[-1]['after']==actions[0]['before'])
        result=report['modes'][mode]=dict(actions=actions,valid_start=valid,sounds=sounds.total(),powered=power.total(),
            first_sound_tick=min((k[0] for k in sounds),default=None),last_tick=raw['last_tick'],passed=False)
        if not valid:continue
        result['rounds']=[]
        for i,start in enumerate(starts):
            want=Counter({(start+lead-1+t,inst,key):v for (t,inst,key),v in expected.items()})
            rows=Counter({(t-start,inst,key,p):v for (t,inst,key,p),v in sounds.items() if (i==0 or t>=start) and (i==1 or t<starts[1])})
            raw_want=Counter({(start+lead-1+t,inst,key):v for (t,inst,key),v in original.items()})
            got,uses=Counter(),Counter()
            for (t,inst,key,p),v in rows.items():got[start+t,inst,key]+=v;uses[p]+=v
            missing=want-got;extra=got-want
            result['rounds'].append(dict(actual=got.total(),missing=missing.total(),extra=extra.total(),
                original_missing=(raw_want-got).total(),original_extra=(got-raw_want).total(),
                missing_sample=missing.most_common(8),extra_sample=extra.most_common(8),positions=len(uses),
                uses_histogram=Counter(uses.values()),coordinate_repeat_exact=rows==reference,
                shared_events=sum(v for v in uses.values() if v>1)))
        predicted_power=Counter({(t+1,i,k,p):v for (t,i,k,p),v in sounds.items()})
        # Only add scheduled silent edges. An audible event there, a missing
        # edge, or a change of pitch must still fail the independent oracle.
        muted = Counter()
        shutters = [m.get('shutter',{})]+[r['bank'] for r in m.get('routes',[])
                                           if r['bank']['layout'] in ('shutter','gray_shutter')]
        for control in shutters:
            for x,y,z,times in control.get('muted',[]):
                p = x,y,z
                i,key = sites[p]
                for t in times:
                    assert reference is not None and not reference[lead-1+2*t,i,key+33,p]
                    for start in starts:
                        muted[start+lead+2*t,i,key+33,p] += 1
        if muted:
            assert max(muted.values())==1 and not (muted & predicted_power)
            result['scheduled_muted'] = muted.total()
            predicted_power.update(muted)
        result['power_exact']=power==predicted_power
        result['power_missing']=(predicted_power-power).total()
        result['power_extra']=(power-predicted_power).total()
        result['site_errors']=sum(v for (t,i,k,p),v in sounds.items() if sites.get(p)!=(i,k-33))
        result['passed']=(not result['site_errors'] and result['power_exact']
            and not raw.get('cancelled_note_events') and not raw.get('custom_head_events')
            and raw['last_tick']>=starts[-1]+lead+max(expected)[0] and
            all(not r['missing'] and not r['extra'] and r['coordinate_repeat_exact'] and r['positions']==boxes for r in result['rounds']))
    report['passed']=all(r['passed'] for r in report['modes'].values())
    report['original_passed']=report['passed'] and original==expected
    if report['passed']:report['reuse_coverage_pct']=pct(result['rounds'][0]['shared_events'],n)
    return report

if __name__=='__main__':
    folder=Path(os.environ.get('DENSE_FULL_INPUT','examples'))
    if len(sys.argv)>1:folder=Path(sys.argv[1])
    reports={f.stem:audit(f) for f in sorted(folder.glob('*_denseLR.schem'))}
    if not reports:raise ValueError('no dense LR exports')
    (OUT/'summary.json').write_text(json.dumps(reports,indent=2,ensure_ascii=False),encoding='utf8')
    audit_summary={}
    for name,r in reports.items():
        modes={}
        for mode,mr in r['modes'].items():
            rounds=mr.get('rounds',[])
            missing=sum(x['missing'] for x in rounds);extra=sum(x['extra'] for x in rounds)
            expected=sum(r['source_events'] for _ in rounds);matched=expected-missing
            launches=[a['tick'] for a in mr['actions'] if a['changed']]
            first_source=min((2*int(n.tick) for n in pynbs.read(str(json.loads((folder/f'{name}.json').read_text(encoding='utf-8-sig'))['song'])).notes),default=None)
            first_expected=None if not launches or first_source is None or r['lead_gt'] is None else launches[0]+r['lead_gt']-1+first_source
            first_delta=None if first_expected is None or mr['first_sound_tick'] is None else mr['first_sound_tick']-first_expected
            modes[mode]=dict(launches=launches,expected=expected,
                matched=matched,missing=missing,extra=extra,power_exact=mr.get('power_exact',False),
                original_missing=sum(x['original_missing'] for x in rounds),
                original_extra=sum(x['original_extra'] for x in rounds),
                first_delta_gt=first_delta,
                sha_matches=True,passed=mr['passed'],
                missing_sample=[x for rd in mr.get('rounds',[]) for x in rd['missing_sample'][:4]][:8],
                extra_sample=[x for rd in mr.get('rounds',[]) for x in rd['extra_sample'][:4]][:8])
        audit_summary[name]=dict(sha256=r['sha256'],notes=r['source_events'],note_blocks=r['materials']['note_block'],
            blocks=r['blocks'],repeaters=r['materials']['repeater'],size=r['size'],radius=r['radius_at_ear'],
            folded_events=r['folded_events'],original_passed=r['original_passed'],normalized_passed=r['passed'],
            lead_gt=r['lead_gt'],sound_lead_gt=(None if r['lead_gt'] is None else r['lead_gt']-1),modes=modes)
    (OUT/'audit_summary.json').write_text(json.dumps(audit_summary,indent=2,ensure_ascii=False),encoding='utf8')
    for name,r in reports.items():
        print(name,{k:r[k] for k in ('other','air','saved_pct','fill_pct','box_density_pct','radius_at_center','radius_lower_bound','passed')},r.get('reuse_coverage_pct'))
    sys.exit(0 if all(r['passed'] for r in reports.values()) else 1)
