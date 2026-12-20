"""Compact three-wide serpentine conveyors, sharing the packed bank clock.

A powered centre feeds both neighbours. Those passive sounders cannot power
another sounder, so adjacent three-wide envelopes can touch. Keep four y
levels per turn: the sand support and the air above the lower note both fit.
"""
from math import dist, prod

from .packed_main import build_main as _packed
from .physical import STONE, _put, _rep
from ..render import world_bounds


def _depth(z):
    # Original centres 4,8,12,... map to 4,7,10,...; keep the inner launch gap.
    return z - (1 if z > 0 else -1) * max(0, (abs(z)-3)//4)


def build_main(events, width, lead=None, *, sites=None):
    """Return (world, lead_rt, stats), retaining the origin and z=-2 ring tap."""
    points = []
    bank, lead, stats = _packed(events, width, lead, sites=points)
    world = {}
    for (x,y,z), state in bank.items():
        # Only the bottom fan changes electrically. Upper return risers may
        # occupy x=0 as well; move those with their own conveyor.
        if x == 0 and y in (-1,0) and abs(z)>4:
            continue
        _put(world, (x,y,_depth(z)), state)
    # Two consecutive 1rt repeaters and a conductor replace 1rt/stone/1rt/
    # stone. The branch input still receives strong power at 2rt per lane.
    for j in range(2,stats['rows']):
        sign = 1 if j%2 else -1
        z = sign*(4+3*(j//2))
        for step in (2,1):
            _put(world,(0,0,z-step*sign),_rep('north' if sign>0 else 'south'))
            _put(world,(0,-1,z-step*sign),STONE)
        _put(world,(0,0,z),STONE)
    for point in points:
        point[2] = _depth(point[2])
    if sites is not None:
        sites.extend(points)
    height = max((p[1] for p in points), default=0)
    x = width//2+4
    steps = sum((u-3)%12 not in (0,11) for u in range(4,x-2))
    ear = (x-1,min(height//2,steps)+1.12,0)
    size = world_bounds(world)['size']
    stats.update(layout='dense', pitch=3, packed_volume=prod(stats['size']),
                 volume=prod(size), size=size, blocks=len(world),
                 radius=round(max((dist(ear,p[:3]) for p in points),default=0),3))
    return world, lead, stats
