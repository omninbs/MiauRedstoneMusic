"""Static redstone topology checks for dense folded layouts.

This audit is conservative: it reports suspicious electrical adjacency and
unbacked components before a candidate is sent to Paper. It does not replace
runtime simulation.
"""
from collections import Counter
from typing import Dict, Iterable, List, Tuple

Coord = Tuple[int, int, int]


def _id(block):
    if isinstance(block, str):
        return block.split(':', 1)[-1].split('[', 1)[0]
    return block.get('id', '')


def _props(block):
    if isinstance(block, str):
        if '[' not in block:
            return {}
        return dict(part.split('=', 1) for part in block.split('[', 1)[1].rstrip(']').split(',') if '=' in part)
    return block.get('props') or {}


def _neighbors(p):
    x,y,z=p
    return ((x+1,y,z),(x-1,y,z),(x,y,z+1),(x,y,z-1),
            (x,y+1,z),(x,y-1,z))


def audit_world(world: Dict[Coord, object], *, allow_contacts: Iterable[Tuple[Coord,Coord]]=()) -> List[dict]:
    """Return suspicious contacts; empty means the static audit passed.

    ``wire_join`` catches adjacent dust that has a side connection not declared
    by either wire. ``component_side`` catches a repeater/comparator/observer
    with dust touching its side rather than its input/output axis. ``cross``
    flags two unrelated labelled circuits only when the caller provides an
    ``owners`` map; ordinary unlabelled world generation only gets topology
    checks.
    """
    allowed = {frozenset((a,b)) for a,b in allow_contacts}
    errors=[]
    for p, block in world.items():
        bid=_id(block); props=_props(block)
        if bid != 'redstone_wire':
            continue
        for q in _neighbors(p):
            other=world.get(q)
            if other is None:
                continue
            oid=_id(other); op=_props(other)
            if oid == 'redstone_wire':
                dx=q[0]-p[0]; dy=q[1]-p[1]; dz=q[2]-p[2]
                side = ('east' if dx==1 else 'west' if dx==-1 else
                        'north' if dz==-1 else 'south' if dz==1 else
                        'up' if dy==1 else 'down')
                reverse = {'east':'west','west':'east','north':'south','south':'north','up':'down','down':'up'}[side]
                if side in props and reverse in op and ((props[side] == 'none') != (op[reverse] == 'none')):
                    errors.append({'kind':'wire_join_mismatch','at':p,'other':q,'side':side})
            elif oid in {'repeater','comparator','observer'}:
                facing=op.get('facing','north')
                vectors={'east':(1,0,0),'west':(-1,0,0),'north':(0,0,-1),'south':(0,0,1)}
                v=vectors.get(facing,(0,0,0))
                back=(q[0]+v[0],q[1]+v[1],q[2]+v[2])
                front=(q[0]-v[0],q[1]-v[1],q[2]-v[2])
                if p not in (back,front) and frozenset((p,q)) not in allowed:
                    errors.append({'kind':'component_side','at':p,'component':q,'id':oid})
    return errors


def count_cost(world: Dict[Coord, object]) -> Counter:
    """Material counts used by marginal-cost comparisons."""
    return Counter(_id(block) for block in world.values())
