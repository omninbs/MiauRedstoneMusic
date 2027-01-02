"""Pack linear tails and returns on an audited export. Replay each result in Paper."""
import argparse
from hashlib import sha256
import json
from math import dist
from pathlib import Path

from refresh_lr_fork import tones, score, block_state, load_structure, save_schem
from miaunoteblock.fractal.logic.linear_pack import compact_linear
from miaunoteblock.fractal.logic.linear_tail import pack_tails
from miaunoteblock.fractal.render import world_bounds


def build(source, summary, out, no_pack=False):
    target = out/source.name
    if target.exists() or target.with_suffix('.json').exists():
        raise FileExistsError(target)
    data = json.loads(source.with_suffix('.json').read_bytes())
    record = json.loads(summary.read_bytes())[source.stem]
    digest = sha256(source.read_bytes()).hexdigest()
    if not record['passed'] or record['sha256'] != digest:
        raise ValueError('unverified baseline')
    if sha256(Path(data['song']).read_bytes()).hexdigest() != data['source_sha256']:
        raise ValueError('changed score')
    raw = load_structure(str(source))
    world = {p: block_state(b) for p, b in raw.items()}
    meta = data['meta']
    sites = meta['sites']
    expected = score(tones(raw), sites)
    before = world_bounds(world)
    tails = pack_tails(world, meta, before)
    # Keep a handle on each physical site while a return may move a whole belt.
    rows = {tuple(site[:3]): site for site in sites}
    edits = [] if no_pack else compact_linear(world, meta)
    for tail in tails:
        moves = [(p, tuple(rows[q][:3])) for p, q in tail['moves']]
        tail['moves'] = moves
        if len(moves) <= 4:
            tail['head'] = moves[0][1]
        else:
            tail['head'] = tuple((a+b)//2 for a, b in zip(moves[0][1], moves[1][1]))
    bounds = world_bounds(world)
    count = sum('repeater[' in s for s in world.values())
    radius = max(dist(meta['ear'], s[:3]) for s in sites)
    if (radius >= 46 or len(world) > len(raw) or count > data['repeaters']
            or any(a > b for a, b in zip(bounds['size'], before['size']))):
        raise ValueError('layout exceeds limits')
    meta.update(bounds, radius=radius)
    data.update(linear_source=digest, linear_tails=tails, linear_pack=edits,
                note_blocks=len(sites), repeaters=count,
                **{k: bounds[k] for k in ('size', 'blocks', 'volume')})
    out.mkdir(parents=True, exist_ok=True)
    save_schem(world, str(target))
    if score(tones(load_structure(str(target))), sites) != expected:
        raise ValueError('changed attacks')
    target.with_suffix('.json').write_text(json.dumps(data, ensure_ascii=False), encoding='utf8')
    print(source.stem, [t['boxes'] for t in tails], edits, bounds, count, radius)
    return target


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('source', 'summary', 'out'):
        parser.add_argument(name, type=Path)
    parser.add_argument('--no-pack', action='store_true', help='merge tails only')
    build(**vars(parser.parse_args()))
