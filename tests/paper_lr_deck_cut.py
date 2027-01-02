"""Disconnect a shared riser output and compare both rounds against the original."""
import json
import sys
from pathlib import Path

from paper_lr_fork_cut import disconnect


def targets(meta):
    """Split each voice by first attack, independent of note placement order."""
    offset = 0
    for route in meta.get('routes', []):
        bank = route['bank']
        for v in bank.get('voices', [bank]):
            count = v['boxes'] if 'boxes' in v else v['notes']
            sites = meta['sites'][offset:offset+count]
            offset += count
            if 'deck_index' in v:
                gate = bank['deck_outputs'][v['deck_index']]
                tick = v['shared_rt'] + v.get('arrival',0) - route['delay_rt']
                yield partition(sites,gate,tick,v)
    for bank in meta.get('banks', []):
        stats = bank['stats']
        sites = meta['sites'][offset:offset+stats['notes']]
        offset += stats['notes']
        if 'deck_output' in stats:
            tick = bank['starts'][0]+stats['shared_rt']-bank['delay']
            yield partition(sites,stats['deck_output'],tick,stats)
    assert offset==len(meta['sites'])


def partition(sites,gate,tick,stats):
    muted = {(x,y,z) for x,y,z,ts in sites if ts[0]>tick}
    assert muted and len(muted)+stats['pickup_boxes']==len(sites)
    assert all(((x,y,z) in muted)==(y>=gate[1]) for x,y,z,ts in sites)
    events = sum(len(ts) for x,y,z,ts in sites if (x,y,z) in muted)
    return tuple(gate),muted,events,stats['shared_rows']


def run(path,intact,out,origin,index=0):
    meta = json.loads(path.with_suffix('.json').read_bytes())['meta']
    gate,muted,lost,_ = list(targets(meta))[index]
    facing = 'west' if meta.get('routes') else 'east'
    return disconnect(path,intact,out,origin,meta,gate,muted,lost,facing)


if __name__=='__main__':
    raise SystemExit(0 if run(*(Path(v) for v in sys.argv[1:4]),*map(int,sys.argv[4:])) else 1)
