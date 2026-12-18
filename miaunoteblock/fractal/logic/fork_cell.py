"""Alternating two-note fork, matched merge and positive pulse output (Java)."""
from .physical import STONE, _bulb, _comp, _note, _rep, _support


def cell(a, b):
    """Return blocks and rt offsets for a west-driven, east-going fork.

    Drive the origin by a repeater, 2..4 rt high, >=32 rt between rises.
    Feed another cell through a repeater from the exit. A and B have
    identical note and merge times. Even calls restore the dark state.
    """
    bulb = (1, 0, 0)
    w = {(0, 0, 0): STONE, bulb: _bulb(False), (4, 0, 0): STONE}
    # Each gate subtracts a copy of the same bulb from a pulse. A samples
    # its previous level (updated at rt 9, after the clock falls by rt 7);
    # B samples its new level (updated at rt 2, before the clock at rt 4).
    for z, tone, clock, sample, tail in [(-4, a, 1, 4, 2), (3, b, 2, 1, 1)]:
        outward, inward = ('south', 'north') if z < 0 else ('north', 'south')
        sign = -1 if z < 0 else 1
        w[1, 0, sign] = _comp(outward)
        for q in range(sign, z, sign):
            w[0, 0, q] = _rep(outward, clock)
            if q != sign:
                w[1, 0, q] = _rep(outward, sample)
            w[4, 0, q] = _rep(inward, 2 if q == 2 else 1)
        w[0, 0, z] = STONE
        w[1, 0, z] = _comp('west').replace('compare,', 'subtract,')
        w[2, 0, z] = _rep('west', tail)
        w[3, 0, z] = _rep('west')
        _note(w, (4, 0, z), tone)
    return _support(w), dict(width=4, delay=10, a_rt=7, b_rt=7,
                             a_pos=(4, 0, -4), b_pos=(4, 0, 3),
                             bulb=bulb, bulb_rt=0)
