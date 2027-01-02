"""Automatic two-pass LR inserts with independently timed piston shutters."""
from collections import Counter,defaultdict
from itertools import product
from math import dist,prod

from .alternating_bank import AlternatingBank
from .loop import _dust
from .physical import STONE, _bulb, _comp, _note, _put, _rep, _support
from .program import _line


def shutter(w, note, step, reach=1):
    """Reserve the full sweep. The final position directly above the note stays air."""
    x,y,z = note
    dx,dy,dz = step
    face = {(0,1,0):'down',(1,0,0):'west',(-1,0,0):'east',
            (0,0,1):'north',(0,0,-1):'south'}[step]
    if reach not in (1,2) or 'note_block' not in w[note]:
        raise ValueError('invalid shutter')
    cells = [(x+j*dx,y+1+j*dy,z+j*dz) for j in range(reach+1)]
    if any(p in w for p in cells):
        raise ValueError('blocked piston sweep')
    if reach==2:
        _put(w,cells[1],'minecraft:glass')
    kind = 'piston' if reach==1 else 'sticky_piston'
    _put(w,cells[-1],f'minecraft:{kind}[extended=false,facing={face}]')
    return cells[-1]


def drive(w, side, tap, targets, reach):
    """Read a dark bulb once per pass. Fan out on a raised, insulated dust line."""
    z = side*(reach+2)
    first,last = min([tap,*targets]),max([tap,*targets])
    if max(abs(x-tap) for x in targets)+reach>15:
        raise ValueError('shutter exceeds dust range')
    _put(w,(tap,0,side),_bulb(False))
    _put(w,(tap,0,2*side),_comp('north' if side>0 else 'south'))
    _put(w,(tap,0,3*side),STONE)
    if reach==2:
        _put(w,(tap,1,3*side),_dust(north='side',south='side'))
    for x in range(first,last+1):
        if (x!=tap or reach==2) and x not in targets:
            _put(w,(x,0,z),STONE)
        # Power the rear support from above. A dust bend alone cannot
        # reliably power a piston on its perpendicular side.
        level = 2 if x in targets else 1
        if level==2:
            _put(w,(x,1,z),STONE)
        links = dict(east='side',west='side')
        if x-1 in targets: links['west']='up'
        if x+1 in targets: links['east']='up'
        if reach==2 and x==tap:
            links['west' if x==first else 'east']='none'
            links['north' if side>0 else 'south']='side'
        _put(w,(x,level,z),_dust(**links))
    return tap,0,side


class ShutterBank(AlternatingBank):
    """Common rail with optional side notes. All pistons start retracted.

    A downstream tap closes the first-only voice AFTER its note. An upstream
    tap closes the second-only voice BEFORE it. Even calls restore both.
    """
    def layouts(self, starts, delay, *, occupied=(), conductors=()):
        voices = self.voices(starts)
        cols = defaultdict(lambda:defaultdict(list))
        for side,(voice,calls) in zip((0,-1,1),voices):
            for t,i,k in sorted(voice.elements()):
                cols[t][side].append(((i,k),calls))
        for t in conductors:
            cols.setdefault(t,defaultdict(list))
        if not cols or any((not row[0] and t not in conductors) or
                           max(len(v) for v in row.values())>1 for t,row in cols.items()):
            return
        sides = [s for s in (-1,1) if any(row[s] for row in cols.values())]
        if not sides:
            return
        w,sites,axis = {(0,0,0):STONE},[],{}
        x,last = 0,-delay
        for t,row in sorted(cols.items()):
            if t<=last:
                return
            x = _line(w,x+1,0,t-last)
            axis[t] = x
            if not row[0]:
                _put(w,(x,0,0),STONE)
            for s,tones in row.items():
                for tone,calls in tones:
                    _note(w,(x,0,s),tone)
                    sites.append((x,0,s,[t+u for u in calls]))
            last = t
        spacing = min(b-a for a,b in zip(starts,starts[1:]))
        options = []
        for side in sides:
            ticks = [t for t,row in cols.items() if row[side]]
            taps = [t for t in axis if all(4<=(u-t)*side<=spacing-4 for u in ticks)]
            targets = [axis[u] for u in ticks]
            options.append([(side,axis[t],targets,reach)
                            for t in taps for reach in (1,2)
                            if max(abs(axis[t]-x) for x in targets)+reach<=15])
        blocked = set(occupied)
        if blocked.intersection(w) or any((a,b+1,c) in blocked for a,b,c,_ in sites):
            return
        for plan in product(*options):
            trial,bulbs,pistons,muted = w.copy(),[],[],[]
            try:
                for side,tap,targets,reach in plan:
                    for u in targets:
                        p = (u,0,side)
                        pistons.append(shutter(trial,p,(0,0,side),reach))
                        ts = next(times for a,b,c,times in sites if (a,b,c)==p)
                        origin = ts[0]-starts[0 if side<0 else 1]
                        muted.append((*p,[origin+t for t in (starts[1::2] if side<0 else starts[::2])]))
                    bulbs.append(drive(trial,side,tap,targets,reach))
            except ValueError:
                continue
            if blocked.intersection(_support(trial)):
                continue
            yield trial,sites,dict(layout='shutter',bulbs=bulbs,pistons=pistons,
                                   voice_boxes=[v.total() for v,_ in voices],
                                   muted=muted,reach=[p[-1] for p in plan])

    def emit(self,starts,delay):
        return min(self.layouts(starts,delay),key=cost)


def inventory(candidate):
    w,sites,info = candidate
    size = tuple(max(a)-min(a)+1 for a in zip(*w))
    return dict(layout=info['layout'],size=size,volume=prod(size),blocks=len(w),
                boxes=len(sites),repeaters=sum('repeater[' in s for s in w.values()),
                pistons=len(info.get('pistons',[])))


def cost(candidate):
    m = inventory(candidate)
    return m['blocks'],m['volume'],m['repeaters']


def alternatives(bank, starts, delay, *, occupied=()):
    """Return nondestructive physical choices. Keep the electronic baseline."""
    electronic = AlternatingBank.emit(bank,starts,delay)
    occupied = set(occupied)
    if not occupied.intersection(electronic[0]) and not any(
            (x,y+1,z) in occupied for x,y,z,_ in electronic[1]):
        yield electronic
    yield from ShutterBank(bank.common,bank.left,bank.right).layouts(starts,delay,occupied=occupied)


def terminal_layouts(world,meta,anchor,forks,starts):
    """Turn out of an existing westbound rail. Reuse its two launch pulses."""
    x,y,z,t = anchor
    left,right = Counter(),Counter()
    for tick,a,b in forks:
        left[tick,*a] += 1
        right[tick,*b] += 1
    bank = ShutterBank(Counter(),left,right)
    ticks = sorted({u for u,i,k in left+right})
    early,late = ticks[0]-4,ticks[-1]+4
    for direction in (-1,1):
        for run in range(2,min(early-t,46)):
            # The edge of each bus must stay clear of neighbouring mechanisms.
            z0 = z+direction*(run+1)
            def pos(p):
                return x-p[0],y+p[1],z0+p[2]
            def reflect(s):
                return s.replace('east','TEMP').replace('west','east').replace('TEMP','west')
            # Spend spare delay on the turn before adding more diodes on X.
            # Keep at least one isolating repeater after the corner.
            approach = min(4*run,early-t-1)
            for local,points,info in bank.layouts(starts,-t-approach,conductors=[early,*ticks,late]):
                w = {pos(p):reflect(s) for p,s in local.items()}
                spare = approach-run
                for h in range(1,run+1):
                    wait = min(spare,3)
                    w[x,y,z+direction*h] = _rep('south' if direction<0 else 'north',1+wait)
                    spare -= wait
                    w[x,y-1,z+direction*h] = STONE
                if w.keys() & world.keys():
                    continue
                if any('note_block' in world.get((a,b-1,c),'') for a,b,c in w):
                    continue
                sites = [[*pos((a,b,c)),ts] for a,b,c,ts in points]
                if any((a,b+1,c) in world or dist(meta['ear'],(a,b,c))>=46 for a,b,c,_ in sites):
                    continue
                muted = [[*pos((a,b,c)),ts] for a,b,c,ts in info['muted']]
                bulbs = [[*pos(p),[[meta['sound_lead_gt']+1+2*(u+offset),i%2==0]
                                    for i,u in enumerate(starts)]]
                         for p,offset in zip(info['bulbs'],(late,early))]
                yield w,sites,dict(info,muted=muted,bulbs=bulbs,
                    pistons=[pos(p) for p in info['pistons']],run=run,approach_rt=approach,
                    direction=direction)


def optimize_tail(world,meta):
    """Replace a complete, identified two-pass fork only after global packing."""
    forks = meta.get('lr_variants',{}).get('forks')
    if not forks or not meta.get('banks') or 'shutter' in meta:
        return False
    branch = meta['banks'][-1]
    stats = branch['stats']
    if stats['layout']!='LR alternating' or len(branch['starts'])!=2 or branch['starts'][0]!=0:
        return False
    n = stats['notes']
    if n!=2*len(forks) or len(meta['bulbs'])<len(forks):
        return False
    notes = meta['sites'][-n:]
    xs,ys,zs = zip(*(s[:3] for s in notes))
    bulbs = meta['bulbs'][-len(forks):]
    rail = bulbs[0][2]
    start = min(xs)+stats['size'][0]
    y = ys[0]
    launch = next((ts for a,b,c,ts in meta['sites'] if (a,b,c)==(start,y,rail)),None)
    if not launch or [t-launch[0] for t in launch]!=list(branch['starts']):
        return False
    old = {p:s for p,s in world.items() if min(xs)<=p[0]<start and
           y-1<=p[1]<=y and min(zs)<=p[2]<=max(zs)}
    if (len(old)!=stats['blocks'] or {p for p,s in old.items() if 'note_block' in s}!=
            {tuple(s[:3]) for s in notes} or
            {p for p,s in old.items() if 'copper_bulb' in s}!={tuple(b[:3]) for b in bulbs}):
        return False
    rest = {p:s for p,s in world.items() if p not in old}
    before = inventory((old,notes,stats))
    bounds = [(min(a),max(a)) for a in zip(*world)]
    candidates = list(terminal_layouts(rest,meta,(start,y,rail,launch[0]),forks,branch['starts']))
    def attacks(blocks,points):
        # Block property order can differ between generated and loaded NBT.
        return Counter((t,tuple(sorted(blocks[x,y,z].split('[')[1].rstrip(']').split(','))))
                       for x,y,z,ts in points for t in ts)
    target = attacks(old,notes)
    options = [v for v in candidates if len(v[0])<len(old) and
               inventory(v)['repeaters']<=before['repeaters'] and
               all(all(lo<=q<=hi for q,(lo,hi) in zip(p,bounds)) for p in v[0])
               and attacks(v[0],v[1])==target]
    if not options:
        return False
    w,sites,info = min(options,key=cost)
    after = inventory((w,sites,info))
    rest.update(w)
    from ..render import world_bounds
    envelope = world_bounds(rest)
    world.clear()
    world.update(rest)
    meta['sites'][-n:] = sites
    meta['bulbs'][-len(bulbs):] = info['bulbs']
    meta['shutter'] = dict(info,before=before,after=after,layouts=len(candidates))
    stats.update(blocks=len(w),size=after['size'],volume=after['volume'],control='shutter')
    meta.update(blocks=len(world),size=envelope['size'],volume=envelope['volume'],
                radius=max(dist(meta['ear'],p[:3]) for p in meta['sites']))
    return True
