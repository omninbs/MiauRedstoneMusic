"""Disconnect one shared linear tail and compare both replays with the intact export."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

from paper_lr_cut import _check_cut, block_state, load_structure
from miaunoteblock.fractal.logic.fork_sustain import _delay


def run(path, intact, out, origin, index=0):
    info = json.loads(path.with_suffix('.json').read_bytes())
    meta = info['meta']
    tail = info['linear_tails'][index]
    digest = sha256(path.read_bytes()).hexdigest()
    for mode in ('silent', 'worldedit'):
        params = json.loads((intact/path.stem/mode/'params.json').read_bytes())
        if params['sha256'] != digest:
            raise ValueError('intact replay belongs to another export')
    world = {p: block_state(b) for p, b in load_structure(str(path)).items()}
    x, y, z = tail['head']
    gate, = [(x-step, y, z) for step, face in ((1, 'west'), (-1, 'east'))
             if _delay(world, (x-step, y, z), face)]
    muted = {tuple(q) for _, q in tail['moves']}
    calls = {tuple(row[:3]): row[3] for row in meta['sites']}
    if len(muted) != tail['boxes'] or any(calls[p] != tail['calls'] for p in muted):
        raise ValueError('stale linear tail coordinates')
    del world[gate]
    return _check_cut(path, intact, out, origin, meta, world, gate, muted,
                      len(muted)*len(tail['calls']))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('path', 'intact', 'out'):
        parser.add_argument(name, type=Path)
    parser.add_argument('--index', type=int, default=0)
    parser.add_argument('--origin', type=int, default=16000)
    raise SystemExit(run(**vars(parser.parse_args())))
