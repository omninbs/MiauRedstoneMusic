"""Re-emit finite clocks on a previously verified layout, preserving all voices."""
import argparse
import json
from hashlib import sha256
from pathlib import Path

from paper_lr_cut import load_structure, block_state, save_schem
from miaunoteblock.fractal.logic.lr_clock import trunk


def refresh(world, routes):
    """Accept only direct-drive banks with matching footprints and components."""
    def state(s):
        return s.partition('[')[0], sorted(s.partition('[')[2].rstrip(']').split(','))
    edits = {}
    for route in routes:
        bank = route['bank']
        count = bank.get('clock_cycles')
        if not count:
            continue
        if count & (count-1) or len(bank['feedback']) != 1:
            raise ValueError('unsupported finite clock')
        local = {}
        trunk(local, 0, pulse_train=(count.bit_length()-1, bank['clock_period']))
        # Stop comparator in the local pattern is at (15,0,32).
        x0,y0,z0 = bank['feedback'][0]
        for (x,y,z),new in local.items():
            if x < -1 or z < 24:
                continue
            p = x0+x-15,y0+y,z0+z-32
            old = world.get(p,'')
            if state(old) == state(new):
                continue
            if p in edits or any(s.partition('[')[0] not in
                    ('minecraft:repeater','minecraft:redstone_wire') for s in (old,new)):
                raise ValueError(f'incompatible clock at {p}')
            edits[p] = new
    return edits


def build(source, summary, out):
    info = json.loads(source.with_suffix('.json').read_bytes())
    row = json.loads(summary.read_bytes())[source.stem]
    digest = sha256(source.read_bytes()).hexdigest()
    if not row['passed'] or row['sha256'] != digest:
        raise ValueError('unverified layout')
    if sha256(Path(info['song']).read_bytes()).hexdigest() != info['source_sha256']:
        raise ValueError('source score changed')
    world = {p:block_state(b) for p,b in load_structure(str(source)).items()}
    edits = refresh(world, info['meta']['routes'])
    world.update(edits)
    count = sum('repeater[' in s for s in world.values())
    if not edits or count >= info['repeaters'] or len(world) != info['blocks']:
        raise ValueError('no improvement')
    info.update(repeaters=count, clock_refresh=dict(baseline_sha256=digest, edits=len(edits)))
    out.mkdir(parents=True, exist_ok=True)
    target = out/source.name
    if target.exists() or target.with_suffix('.json').exists():
        raise FileExistsError(target)
    save_schem(world, str(target))
    target.with_suffix('.json').write_text(json.dumps(info,ensure_ascii=False),encoding='utf8')
    return target


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('source','summary','out'):
        parser.add_argument(name,type=Path)
    print(build(**vars(parser.parse_args())))
