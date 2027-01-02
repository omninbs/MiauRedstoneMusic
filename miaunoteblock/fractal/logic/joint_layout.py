"""Generate oriented, independent edits for a verified Gray tree."""
from copy import deepcopy
from functools import lru_cache
import re

from .fork_sustain import candidates, recenter
from .loop_schedule import loops, event_count
from .physical import DIRECTIONS
from .shared_delay import bridges, riser_waits
from .sustain_reuse import proposals


class Frame:
    """Integer orthogonal basis, from world coordinates into template coordinates."""
    def __init__(self, u, v):
        self.u,self.v = u,v
        self.names = {name:DIRECTIONS[self.to_local((x,0,z))[::2]]
                      for (x,z),name in DIRECTIONS.items()}
        self.inverse = {v:k for k,v in self.names.items()}

    def to_local(self,p):
        x,y,z = p
        return x*self.u[0]+z*self.u[1],y,x*self.v[0]+z*self.v[1]

    def to_world(self,p):
        a,y,b = p
        return a*self.u[0]+b*self.v[0],y,a*self.u[1]+b*self.v[1]

    @lru_cache(maxsize=4096)
    def state(self,s,reverse=False):
        mapping = self.inverse if reverse else self.names
        return re.sub(r'\b(north|east|south|west)\b',lambda m:mapping[m[0]],s)

    def restore(self,c):
        item = dict(c,frame=(self.u,self.v))
        for k in ('tap','moved','note','endpoint'):
            if k in c:
                item[k] = self.to_world(c[k])
        for k in ('delete','remove_sites'):
            if k in c:
                item[k] = {self.to_world(p) for p in c[k]}
        item['add'] = {self.to_world(p):self.state(s,True) for p,s in c['add'].items()}
        if 'inputs' in c:
            item['inputs'] = {self.to_world(p) for p in c['inputs']}
        if 'new_sites' in c:
            item['new_sites'] = [[*self.to_world(p),ts] for *p,ts in c['new_sites']]
        return item


FRAMES = tuple(Frame(u,v) for u in DIRECTIONS for v in DIRECTIONS
               if u[0]*v[0]+u[1]*v[1]==0)


def options(world,meta,by):
    routes = meta.get('routes',[])
    if not routes or not routes[0]['bank'].get('gray_readers') or not meta.get('phase'):
        return
    seen = set()
    for frame in FRAMES:
        local = {frame.to_local(p):frame.state(s) for p,s in world.items()}
        tones = {frame.to_local(p):tone for p,tone in by.items()}
        ear = frame.to_local(meta['ear'])
        first = 0
        for i,v in enumerate(routes[0]['bank']['voices']):
            last = first+v['boxes']
            rows = [[*frame.to_local(p),ts] for *p,ts in meta['sites'][first:last]]
            first = last
            if len(v['calls'])<2 or len(v['calls'])%2:
                continue
            sources = [('wait',bridges(local,rows,v,ear)),
                       ('riser',riser_waits(local,rows,v))]
            # The paste order can pulse an east-facing observer at load.
            # Keep the validated west-facing feeder on either rail direction.
            if frame.u==(1,0):
                sources.append(('fork',candidates(local,rows,v['calls'],tones,ear)))
                for tight in (True,False):
                    sources.append(('rail',proposals(local,rows,v['calls'],tones,ear,
                        include_costly=True,bidirectional=True,tight_lock=tight)))
            for kind,gen in sources:
                for c in gen:
                    op = frame.restore(c)
                    if kind in ('rail','fork'):
                        # A support next to a glass stair can sever Gray
                        # selection without occupying any existing block.
                        lower = {p for p in op['add'] if p[1]<=op['tap'][1]-2}
                        if any('redstone_wire[' in world.get(p,'') or
                               world.get(p)=='minecraft:glass'
                               for p in _border(lower)-op['add'].keys()):
                            continue
                    if any(not all(a<=b<=d for a,b,d in zip(meta['min'],p,meta['max']))
                           for p in op['add']):
                        continue
                    key = (frozenset(op['add'].items()),frozenset(op['delete']))
                    if key in seen:
                        continue
                    seen.add(key)
                    op.update(kind=kind,voice=i)
                    yield op


def _prepare(op,world,meta,by):
    """Price the actual edit including side notes moved onto vacant conductors."""
    trial = world.copy()
    for p in op['delete']:
        del trial[p]
    trial.update(op['add'])
    moves = {}
    if 'moved' in op:
        moves[op.get('note',op['tap'])] = op['moved']
    if 'remove_sites' in op:
        voices = meta['routes'][0]['bank']['voices']
        i = op['voice']
        first = sum(v['boxes'] for v in voices[:i])
        rows = [row.copy() for row in meta['sites'][first:first+voices[i]['boxes']]
                if tuple(row[:3]) not in op['remove_sites'] and tuple(row[:3]) not in moves]
        for y in sorted({q[1] for q in op['remove_sites']}):
            for src,dst in recenter(trial,rows,by,y,meta['ear']):
                moves[src] = dst
                x,j,z = src
                op['delete'].update((src,(x,j-1,z)))
                x,j,z = dst
                op['add'][dst] = trial[dst]
                op['add'][x,j-1,z] = trial[x,j-1,z]
                op['delete'].discard((x,j-1,z))
    op['moves'] = list(moves.items())
    op['saved'] = len(world)-len(trial)
    op['boxes'] = len(op.get('remove_sites',()))-len(op.get('new_sites',()))
    op['diodes'] = (sum('repeater[' in world.get(p,'') for p in op['delete'] | op['add'].keys())
                    - sum('repeater[' in s for s in op['add'].values()))
    op['touched'] = op['delete'] | op['add'].keys()
    if 'endpoint' in op:
        # The earlier wait supplies the second riser. A separate edit
        # changing that source would invalidate the phase calculation.
        op['touched'].add(op['endpoint'])
        op['touched'].update(op.pop('inputs'))
    return op


def _border(points):
    return {(x+a,y+b,z+c) for x,y,z in points for a,b,c in
            ((0,0,0),(0,1,0),(0,-1,0),(1,0,0),(-1,0,0),(0,0,1),(0,0,-1))}


def beam(ops,width=64):
    """Apply the material caps to whole plans, keeping the untouched input."""
    if width<1:
        raise ValueError('empty beam')
    ranked = sorted(range(len(ops)),key=lambda i:(ops[i]['saved']-ops[i]['boxes'],
                                                    ops[i]['diodes']),reverse=True)
    states = [(0,0,0,())]
    conflicts = []
    for op in ops:
        border = _border(op['touched'])
        conflicts.append({j for j,other in enumerate(ops) if border & other['touched']})
    # Non-negative material credits are visited first. Keep states even
    # if they have not paid for themselves yet but remaining credits could.
    rest = sum(max(0,o['diodes']) for o in ops)
    for i in ranked:
        op = ops[i]
        rest -= max(0,op['diodes'])
        extra = []
        for boxes,saved,diodes,selected in states:
            if conflicts[i].intersection(selected):
                continue
            b,s,r = boxes+op['boxes'],saved+op['saved'],diodes+op['diodes']
            if s>=b and r+rest>=0:
                extra.append((b,s,r,selected+(i,)))
        feasible = [entry for entry in states+extra if entry[2]+rest>=0]
        states = sorted(feasible,key=lambda e:(e[0],e[1],e[2]),reverse=True)[:width]
        if (0,0,0,()) not in states:
            states.append((0,0,0,()))
    return states


def describe(op):
    return {k:v for k,v in op.items() if k not in
            ('delete','add','remove_sites','new_sites','touched')}


def _apply(trial,meta,op):
    for p in op['delete']:
        del trial[p]
    trial.update(op['add'])
    voices = meta['routes'][0]['bank']['voices']
    i = op['voice']
    voice = voices[i]
    before = event_count(voice)
    first = sum(v['boxes'] for v in voices[:i])
    last = first+voice['boxes']
    moves = dict(op['moves'])
    removed = op.get('remove_sites',set())
    rows = [[*moves.get(tuple(p),p),ts] for *p,ts in meta['sites'][first:last]
            if tuple(p) not in removed]
    if 'new_sites' in op:
        phase = meta['phase']['voices']
        if phase[i]['calls']!=voice['calls']:
            raise ValueError('phase group not aligned')
        starts = op['starts'] if 'starts' in op else [op['start']]
        new = op['new_sites']
        voice['loops'] = loops(voice)+[dict(boxes=len(new),length=op['length'],
            offsets=[u-starts[0] for u in starts],tap=op['tap'])]
        voice.pop('loop_sites',None)
        voice.pop('loop_strikes',None)
        phase[i]['boxes'] -= len(removed)
        phase.extend(dict(calls=[t-ts[0] for t in ts],boxes=1) for *_,ts in new)
        rows.extend(new)
    meta['sites'][first:last] = rows
    voice['boxes'] = len(rows)
    voice['blocks'] -= op['saved']
    if event_count(voice)!=before:
        raise ValueError('voice event count changed')


def search(world,meta,by,width=64):
    ops = [_prepare(op,world,meta,by) for op in options(world,meta,by)]
    return ops,beam(ops,width)


def apply_plan(world,meta,ops,plan):
    boxes,saved,diodes,ids = plan
    trial = world.copy()
    copy = deepcopy(meta)
    for i in ids:
        _apply(trial,copy,ops[i])
    if (len(world)-len(trial)!=saved or len(meta['sites'])-len(copy['sites'])!=boxes
            or sum('repeater[' in s for s in world.values())-
            sum('repeater[' in s for s in trial.values())!=diodes):
        raise ValueError('joint edits have inconsistent costs')
    return trial,copy
