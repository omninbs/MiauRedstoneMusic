"""One-shot, folded main bank with three horizontal slots per conductor.

Like the three-slot tracks in nbs-fractal's torrent.rs, a group uses the
centre first, then its two neighbours. Only the centre is strongly powered.
"""
from collections import defaultdict
from math import dist, sqrt

from .physical import STONE, _note, _put, _rep, _support
from .program import _line
from .stacked import fold_rows


def _tracks(events, width):
    chords = defaultdict(list)
    for (t, i, k), n in sorted(events.items()):
        if any(type(x) is not int for x in (t, i, k, n)) or min(t, n) < 0:
            raise ValueError('expected integer events with nonnegative ticks and counts')
        if n:
            chords[t].extend([(i, k)] * n)
    groups = [(t, [tones[j:j+3] for j in range(0, len(tones), 3)])
              for t, tones in chords.items()]
    if not groups:
        return []
    # Each extra group costs roughly 1.5 cells beyond the rest delay.
    # Balance the resulting half-height (3*groups/width/rows) against
    # the bank half-depth (2*rows), allowing for the fixed rest height.
    total = sum(len(batch) for _, batch in groups)
    count = max(max(len(batch) for _, batch in groups), round(sqrt(2.5*total/width)))
    rows = [[] for _ in range(count)]
    lengths = [0]*count
    end = [-1]*count
    for t, batch in groups:
        order = sorted(range(count), key=lambda j: lengths[j]+(t-end[j]+3)//4)
        for j, tones in zip(order, batch):
            lengths[j] += 1+(t-end[j]+3)//4
            end[j] = t
            rows[j].append((t, tones))
    return sorted((row for row in rows if row), key=lambda row: row[0][0])


def build_main(events, width, lead=None, *, sites=None):
    """Return (local folded bank, lead_rt, statistics) for a Counter of notes.

    Lead is measured from the stone at (0,0,0), excluding the launcher.
    The ring tap at (0,0,-2) is present even for an empty Main. The caller
    must check the final listening radius after adding the lower banks.
    """
    if type(width) is not int or width < 8:
        raise ValueError('width must be at least 8')
    rows = _tracks(events, width)
    # Centres at +/-4, +/-8, ... keep both sides clear of the launch pad
    # (z=-1..1), risers and adjacent banks. Fan costs 1 rt per 2 blocks.
    required = max((2*(j//2+1)+1-row[0][0] for j,row in enumerate(rows)), default=0)
    if lead is None:
        lead = max(2, required)
    if type(lead) is not int or lead < 0 or lead < required:
        raise ValueError('missing isolation delay')
    top = {(0,0,0): STONE, (0,0,-1): _rep('south'), (0,0,-2): STONE}
    lanes = {}
    for j, row in enumerate(rows):
        side = 1 if j % 2 else -1
        branch = 2*(j//2+1)
        z = side*2*branch
        lanes[z] = row
        for u in (z-2*side, z):
            if u != -2:
                _put(top, (0,0,u-side), _rep('north' if side > 0 else 'south'))
                _put(top, (0,0,u), STONE)
        x, last = 1, branch-lead
        for t, tones in row:
            x = _line(top, x, z, t-last)
            _note(top, (x,0,z), tones[0])
            x, last = x+1, t

    # Locate actual centres after folding: the turn advances a column early
    # whenever the nominal next layer would start with a note instead of a diode.
    folded, stats = fold_rows(_support(top), width)
    centres = defaultdict(list)
    for (x,y,z), block in folded.items():
        if 'note_block[' in block:
            centres[z].append((x,y))
    sizes = [0]*4
    for z, row in lanes.items():
        positions = sorted(centres[z], key=lambda p: (p[1], -p[0] if p[1] % 8 else p[0]))
        inward = -1 if z > 0 else 1
        for (x,y), (tick,tones) in zip(positions, row, strict=True):
            if sites is not None:
                sites.extend([x,y,z+dz,[tick]] for dz in (0,inward,-inward)[:len(tones)])
            sizes[len(tones)] += 1
            for dz,tone in zip((inward,-inward), tones[1:]):
                _note(folded, (x,y,z+dz), tone)
    notes = [(x,y,z) for (x,y,z),b in folded.items() if 'note_block[' in b]
    if any((x,y+1,z) in folded for x,y,z in notes):
        raise ValueError('blocked note')
    height = max((p[1] for p in notes), default=0)
    x = width//2+4
    steps = sum((u-3)%12 not in (0,11) for u in range(4,x-2))
    ear = (x-1,min(height//2,steps)+1.12,0)
    from ..render import world_bounds
    stats.update(singles=sizes[1], doubles=sizes[2], triples=sizes[3], notes=len(notes),
                 rows=len(rows), blocks=len(folded), size=world_bounds(folded)['size'],
                 radius=round(max((dist(ear,p) for p in notes), default=0),3))
    return folded, lead, stats
