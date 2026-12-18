"""JE LR primitives. Coordinates are block positions; times are game ticks."""
from .templates import get
from .copper_song import _nb, _base

STONE = 'minecraft:smooth_stone'
LEVER = 'minecraft:lever[face=floor,facing=east,powered=false]'
DIRECTIONS = {(1, 0): 'west', (-1, 0): 'east', (0, 1): 'north', (0, -1): 'south'}


def _put(w, p, state):
    if p in w:
        raise ValueError(f'overlap at {p}')
    w[p] = state


def _support(w):
    for (x, y, z), state in list(w.items()):
        if any(k in state for k in ('wire', 'repeater', 'comparator', 'face=floor')):
            w.setdefault((x, y-1, z), STONE)
    return w


def _note(w, p, tone):
    i, k = tone
    if not (0 <= i < 16 and 33 <= k <= 57):
        raise ValueError(f'unsupported tone: {tone}')
    x, y, z = p
    _put(w, p, _nb(tone))
    _put(w, (x, y-1, z), _base(tone))
    if i == 3:
        _put(w, (x, y-2, z), STONE)


def _bulb(lit, powered=False):
    return f'minecraft:waxed_copper_bulb[lit={str(lit).lower()},powered={str(powered).lower()}]'


def _comp(side, on=False):
    return f'minecraft:comparator[facing={side},mode=compare,powered={str(on).lower()}]'


def _rep(side, delay=1):
    return f'minecraft:repeater[facing={side},delay={delay},locked=false,powered=false]'


def loop_pair(first=(0, 33), second=(0, 38)):
    """LR10, one lever change per playback; retain the observer's output conductor."""
    w = {}
    for p, state in get('LR-循环触发-双循环衔接').blocks.items():
        x, _, z = p
        if p in ((0, 0, 0), (14, 0, 11), (8, 0, 4)) or 'snow' in state:
            continue
        if 'note_block' in state:
            _note(w, p, first if z < 6 else second)
        else:
            w[p] = state.replace('powered=true', 'powered=false') if 'lever' in state else state
    return _support(w), (1, 0, 3)


def ripple(path, initial=0):
    """Bulb positions LSB first; adjacent bits are two blocks apart, turns at bulbs."""
    if not path or not 0 <= initial < 1 << len(path):
        raise ValueError('invalid counter width or initial value')
    w = {}
    for i, p in enumerate(path):
        if i:
            q = path[i-1]
            delta = (p[0]-q[0], p[2]-q[2])
            if p[1] != q[1] or delta not in ((2,0),(-2,0),(0,2),(0,-2)):
                raise ValueError('carry needs one horizontal comparator')
            step = delta[0]//2, delta[1]//2
            _put(w, (q[0]+step[0], q[1], q[2]+step[1]), _comp(DIRECTIONS[step], lit))
        powered = bool(i and not (initial >> (i-1)) & 1)
        lit = not (initial >> i) & 1
        _put(w, p, _bulb(lit, powered))
    return _support(w)


def scheduler(seq=((0,34),(0,35))):
    """Fold like 成品2. Overflow feeds one phrase on rises 8, 16, ..."""
    w = ripple([(1,0,0), (1,0,2), (3,0,2)])
    w[0,0,0] = LEVER
    w[4,0,2] = _comp('west', True)
    w[5,0,2] = _bulb(False, True)
    w[6,0,2] = _comp('west')
    w[6,0,3] = 'minecraft:observer[facing=north,powered=false]'
    for i, tone in enumerate(seq):
        if i:
            w[6,0,3+2*i] = _rep('north')
        _note(w, (6,0,4+2*i), tone)
    return _support(w), (0,0,0)


def _clock(period):
    from .dispatch import _timer
    w = {(-2,0,0): 'minecraft:lever[face=wall,facing=west,powered=false]',
         (-1,0,0): 'minecraft:observer[facing=west,powered=false]',
         (0,0,0): STONE}
    _timer(w, 0, period)
    return w


def timed_pair(a, b):
    """Two contiguous monophonic phrases, one optional contiguous difference."""
    if len(a) != len(b) or len(a) < 6:
        raise ValueError('expected two equal phrases of at least six ticks')
    diff = [i for i, (u,v) in enumerate(zip(a,b)) if u != v]
    w = _clock(len(a))
    if diff:
        start, stop = diff[0], diff[-1]+1
        if start < 2:
            raise ValueError('insufficient lead for side tap')
        for sign,seq,side in ((-1,a,'south'),(1,b,'north')):
            x = 4+2*(start-1)
            w[x,0,sign] = _bulb(sign==1)
            w[x,0,2*sign] = _comp(side, sign==1)
            for j in range(stop-start):
                if j:
                    w[x+2*j-1,0,3*sign] = _rep('west')
                _note(w, (x+2*j,0,3*sign), seq[start+j])
    for i,tone in enumerate(a):
        x = 4+2*i
        w[x-1,0,0] = _rep('west')
        if diff and start <= i < stop:
            w[x,0,0] = STONE
        else:
            _note(w, (x,0,0), tone)
    return _support(w), (-2,0,0)


def compile_phrase(song):
    """Choose a fully wired, standalone 10 TPS phrase by placed block count."""
    from .lr_fit import compare_lr_segments
    from .dispatch import dispatch_candidates
    notes = sorted(song.notes, key=lambda n: n.tick)
    if not notes or notes[0].tick != 0 or any(a.tick == b.tick for a, b in zip(notes, notes[1:])):
        raise ValueError('expected monophonic input starting at zero')
    dense = notes[-1].tick == len(notes) - 1
    seq = [n.pitch_key for n in notes]
    w = {(-2,0,0): 'minecraft:lever[face=wall,facing=west,powered=false]',
         (-1,0,0): 'minecraft:observer[facing=west,powered=false]'}
    x, previous = 0, 0
    for note in notes:
        while previous < note.tick:
            delay = min(4, note.tick - previous)
            _put(w, (x, 0, 0), _rep('west', delay))
            x += 1
            previous += delay
        _note(w, (x, 0, 0), note.pitch_key)
        x += 1
    candidates = {'linear': (_support(w), (-2,0,0), 2)}
    if dense and len(seq)==24 and len(set(seq[:10]))==len(set(seq[10:]))==1:
        candidates['LR10'] = (*loop_pair(seq[0], seq[10]), 6)
    half = len(seq)//2
    if dense and len(seq)%2 == 0 and half >= 6:
        plan = compare_lr_segments(song, 0, half, half)
        if plan.saved_notes and seq[:2] == seq[half:half+2]:
            candidates['pair'] = (*timed_pair(seq[:half],seq[half:]), 6)
    for name, blocks, timing in dispatch_candidates(notes):
        candidates[name] = (blocks, timing['lever'], timing['lead_gt'])
    costs = {name:len(item[0]) for name,item in candidates.items()}
    choice = min(costs,key=costs.get)
    world,lever,lead = candidates[choice]
    return world, {'choice':choice, 'blocks':costs, 'lever':lever, 'lead_gt':lead,
                   'saved_blocks':costs['linear']-costs[choice]}


def alternating(a, b):
    """Complementary LR1 rails, one phrase for each rising edge."""
    if not a or len(a) != len(b):
        raise ValueError('equal positive phrase lengths required')
    w = {(0,0,1): LEVER, (1,0,1): _rep('west'), (2,0,1): STONE}
    for z, seq in ((0,a),(2,b)):
        on = z == 2
        w[2,0,z] = _bulb(on)
        w[3,0,z] = _comp('west', on)
        for i,tone in enumerate(seq):
            x = 4 + i * 2
            if i:
                w[x-1,0,z] = _rep('west')
            _note(w, (x,0,z), tone)
            if on:
                for pos in ([(x-1,0,z)] if i else []) + [(x,0,z)]:
                    w[pos] = w[pos].replace('powered=false', 'powered=true')
    return _support(w), (0,0,1)
