"""Finite pulse schedule and two-level copper address decoder (Java edition)."""
from .physical import STONE, _put, _support, _bulb, _comp, _rep, _note


def _timer(w, x, separation):
    """OR two isolated paths into one conductor. Units: repeater ticks."""
    depth = 2 + max(0, (separation - 4) // 8)
    path = [(x,z,'north') for z in range(1,depth)] + [(x+1,depth,'west')]
    path += [(x+2,z,'south') for z in range(depth-1,0,-1)]
    # Direct route takes 1 rt. A delayed path must add exactly separation
    # rt relative to that route, including both legs and the turn.
    extra = separation + 1 - len(path)
    if not 0 <= extra <= 3*len(path):
        raise ValueError('unrepresentable separation')
    _put(w,(x+1,0,0),_rep('west'))
    for u,z,side in path:
        add = min(3,extra)
        _put(w,(u,0,z),_rep(side,1+add))
        extra -= add
    for u,z in ((x,depth),(x+2,depth),(x+2,0)):
        _put(w,(u,0,z),STONE)


def _feedback(w, x, period, bits):
    """Close the master clock after 2**bits rising edges (all times in rt)."""
    from .physical import ripple
    # Tap the outbound line at z=2. A carry-only bulb just beyond the MSB
    # changes on wrap, so a single observer sees both even and odd stops.
    end = x-2*bits-1
    chain = [(x-1-2*i,0,2) for i in range(bits+1)]
    for p,v in ripple(chain,1 << bits).items():
        _put(w,p,v)
    _put(w,(end,0,3),_comp('north'))
    _put(w,(end,0,4),'minecraft:observer[facing=north,powered=false]')
    _put(w,(end,0,5),_rep('north',4))
    # Side pulse: [bits+6, bits+10). Send the main pulse at bits+7.
    # Re-shape the feedback before gating: a 4 rt return pulse would
    # outlive the stop signal. The observer gives a fresh 1 rt pulse.
    for z in (2,6):
        _put(w,(x,0,z),STONE)
    _put(w,(x,0,1),_rep('north'))
    _put(w,(x,0,3),_bulb(False))
    _put(w,(x,0,4),_comp('north'))
    _put(w,(x,0,5),'minecraft:observer[facing=north,powered=false]')
    delay, remainder = divmod(bits+5, 2*bits)
    for i in range(2*bits):
        _put(w,(x-1-i,0,6),_rep('east',delay + (i < remainder)))
    _put(w,(end,0,6),_comp('east').replace('compare,','subtract,'))
    # Extend the isolated return line west only if the existing repeaters
    # at their maximum delay cannot absorb the remaining period.
    base = 1 + (bits+7) + 1
    # The three straight runs have 2*width + 3 + x-end repeaters.
    width = max(2, (period-base-4*(3+x-end)+7)//8)
    left2 = end-width
    for z in (0,6):
        _put(w,(left2,0,z),STONE)
    path = [(u,6,'east') for u in range(end-1,left2,-1)]
    path += [(left2,z,'south') for z in range(5,0,-1)]
    path += [(u,0,'west') for u in range(left2+1,x)]
    extra = period-base-len(path)
    if not 0 <= extra <= 3*len(path):
        raise ValueError('feedback period outside route capacity')
    for u,z,side in path:
        add = min(extra,3)
        _put(w,(u,0,z),_rep(side,1+add))
        extra -= add


def dispatch_candidates(notes):
    """Match exact ABCD rounds on the original tick grid, including rests.

    Each non-empty slot contains consecutive notes followed by optional silence.
    Dense input uses equal slots; separated runs can have alternating lengths.
    """
    runs = []
    for n in notes:
        if not runs or n.tick != runs[-1][0] + len(runs[-1][1]):
            runs.append((n.tick, []))
        runs[-1][1].append(n.pitch_key)
    for rounds in (8, 4, 2):
        count = 4 * rounds
        if len(runs) == 1 and len(notes) % count == 0:
            gap = len(notes) // count
            cycle = gap * 2
            row = runs[0][1]
            if row != row[:4*gap] * rounds:
                continue
            bank = [row[j*gap:(j+1)*gap] for j in range(4)]
        elif len(runs) == count:
            gap, cycle = runs[1][0], runs[2][0]
            bank = [s for _, s in runs[:4]]
            if any(t != (i//2)*cycle + (i%2)*gap or s != bank[i%4]
                   for i, (t, s) in enumerate(runs)):
                continue
        else:
            continue
        if min(gap, cycle-gap) < 6 or cycle > 128:
            continue
        for feedback in (False, True):
            if feedback and cycle < 17 + 3*rounds.bit_length():
                continue
            world, stats = dispatch4(bank, gap=gap, cycle=cycle, rounds=rounds,
                                     feedback=feedback)
            name = 'feedback' if feedback else 'open'
            yield f'{name}4x{rounds}', world, stats


def dispatch4(phrases, *, gap=24, cycle=96, rounds=1, feedback=False):
    """Play A,B,C,D with alternating start gaps gap, cycle-gap (10 TPS).

    One lever transition launches the complete finite schedule. The event
    count is 4*rounds; each address must wrap before the next launch.
    """
    bank = [tuple(s) for s in phrases]
    if len(bank)!=4 or not all(bank):
        raise ValueError('need four nonempty phrases')
    if not all(type(n) is int for n in (gap,cycle,rounds)) or rounds not in (1,2,4,8):
        raise ValueError('integer times and 1,2,4,8 rounds required')
    if min(gap,cycle-gap)<6 or cycle>128:
        raise ValueError('each gap needs >=6 rt and cycle <=128 rt')
    if any(len(s) > (gap if i%2==0 else cycle-gap) for i,s in enumerate(bank)):
        raise ValueError('phrase extends into next slot')
    bits = rounds.bit_length()
    w = {}
    if feedback:
        periods = [gap]
        x = -4
        lever = (-6,0,-2)
        w[lever] = 'minecraft:lever[face=wall,facing=north,powered=false]'
        w[-6,0,-1] = 'minecraft:observer[facing=north,powered=false]'
        w[-6,0,0] = STONE
        _feedback(w,-6,cycle,bits)
        w[-5,0,0] = _rep('west')
    else:
        periods = [cycle << i for i in reversed(range(bits))] + [gap]
        x = -4 * len(periods)
        lever = (x-2,0,0)
        w[lever] = 'minecraft:lever[face=wall,facing=west,powered=false]'
        w[x-1,0,0] = 'minecraft:observer[facing=west,powered=false]'
    w[x,0,0] = STONE
    for period in periods:
        _timer(w,x,period)
        _put(w,(x+3,0,0),_rep('west'))
        _put(w,(x+4,0,0),STONE)
        x += 4
    # Root emits on 1,3,... and 2,4,... . Each child toggles only on
    # its own parent rising, so no transient binary address is sampled.
    for sign, side in ((-1,'south'), (1,'north')):
        high = sign == 1
        _put(w,(0,0,sign),_bulb(high))
        _put(w,(0,0,2*sign),_comp(side,high))
        _put(w,(0,0,3*sign),STONE)
        index = int(high)
        for upper in (False,True):
            if upper:
                _put(w,(0,0,4*sign),_bulb(True,high))
                _put(w,(0,0,5*sign),_comp(side,True))
                x,z = 0,6*sign
            else:
                _put(w,(1,0,3*sign),_bulb(False,high))
                _put(w,(2,0,3*sign),_comp('west'))
                x,z = 3,3*sign
            # LR10 edge conditioner. In particular the idle-high D output
            # must not play when its comparator initializes on chunk load.
            _put(w,(x,0,z),_bulb(False,upper))
            _put(w,(x+1,0,z),_comp('west'))
            _put(w,(x+2,0,z),'minecraft:observer[facing=west,powered=false]')
            x += 3
            for j,tone in enumerate(bank[index+2*upper]):
                if j:
                    _put(w,(x+2*j-1,0,z),_rep('west'))
                _note(w,(x+2*j,0,z),tone)
    _support(w)
    return w, {'lever':lever, 'lead_gt':16 if feedback else 10+4*len(periods),
               'blocks':len(w), 'feedback':feedback, 'cycle_rt':cycle, 'rounds':rounds,
               'starts_gt':[2*(i*cycle+d) for i in range(2*rounds) for d in (0,gap)],
               'notes':rounds*sum(map(len,bank)), 'periods_rt':periods}
