"""A common voice and two alternating partial voices on a shared pulse train."""
from collections import Counter, defaultdict
from dataclasses import dataclass

from .physical import STONE, _bulb, _comp, _note, _put, _rep, _support
from .program import _line


@dataclass
class AlternatingBank:
    common: Counter
    left: Counter
    right: Counter

    def total(self):
        return sum(voice.total() for voice in (self.common, self.left, self.right))

    def voices(self, starts):
        if not starts or len(starts) % 2:
            raise ValueError('alternating banks require even calls for automatic reset')
        return ((self.common, starts), (self.left, starts[::2]), (self.right, starts[1::2]))

    def expand(self, starts):
        result = Counter()
        for voice, calls in self.voices(starts):
            for (t,i,k), n in voice.items():
                for u in calls:
                    result[t+u,i,k] += n
        return result

    def required(self):
        return max(0, 5-min(t for v in (self.common,self.left,self.right) for t,i,k in v))

    def emit(self, starts, delay):
        # The ramp drives this stone. Two complementary bulbs toggle immediately.
        # A delayed pulse reaches both subtract gates after their side inputs settle.
        # Only the low side passes it. No initially powered audio rail is needed.
        w = {(0,0,0): STONE, (1,0,0): _rep('west',3), (2,0,0): STONE}
        # Pay upstream compensation once before the split. This also keeps
        # both branch lengths independent of the final bank's Z position.
        feeder_delay = delay + min(t for v,_ in self.voices(starts) for t,i,k in v) - 5
        if feeder_delay < 0:
            raise ValueError('insufficient setup time for alternating gate')
        delay -= feeder_delay
        points, gates, bulbs = [], [], []
        for side, (voice, calls) in zip((0,-1,1), self.voices(starts)):
            if not voice:
                continue
            if side:
                direction = 'north' if side > 0 else 'south'
                bulb = (0,0,side)
                gate = (2,0,side)
                _put(w, bulb, _bulb(side < 0))
                _put(w, (1,0,side), _comp('west'))
                _put(w, gate, _comp(direction).replace('mode=compare','mode=subtract'))
                _put(w, (2,0,2*side), STONE)
                gates.append(gate)
                bulbs.append(bulb)
                x,z,dx,dz = 2,2*side,0,side
            else:
                direction = 'west'
                _put(w,(3,0,0),_rep(direction))
                _put(w,(4,0,0),STONE)
                x,z,dx,dz = 4,0,1,0
            columns = defaultdict(list)
            for t,i,k in sorted(voice.elements()):
                columns[t].append((i,k))
            last = 4-delay
            for tick, tones in columns.items():
                wait = tick-last
                if wait <= 0 or len(tones)>3:
                    raise ValueError('invalid alternating column timing or fanout')
                while wait:
                    x,z = x+dx,z+dz
                    step = min(4, wait)
                    _put(w,(x,0,z),_rep(direction,step))
                    wait -= step
                x,z = x+dx,z+dz
                for slot,tone in zip((0,-1,1),tones):
                    p = (x+slot*dz,0,z+slot*dx)
                    _note(w,p,tone)
                    points.append((*p,[tick+u for u in calls]))
                last = tick
        if feeder_delay:
            feeder = {(0,0,0): STONE}
            x = _line(feeder,1,0,feeder_delay)
            for (u,y,z),state in w.items():
                _put(feeder,(u+x,y,z),state)
            w = feeder
            points = [(u+x,y,z,times) for u,y,z,times in points]
            gates = [(u+x,y,z) for u,y,z in gates]
            bulbs = [(u+x,y,z) for u,y,z in bulbs]
        return _support(w), points, dict(layout='alternating', gates=gates, bulbs=bulbs,
                                        voice_boxes=[v.total() for v,_ in self.voices(starts)])


def split_alternating(score, starts, width=None):
    """Allocate common and alternating partial chords across the whole score."""
    from .content_lr import ContentIndex
    if len(starts)<4 or len(starts)%2 or starts[0]!=0:
        return None
    rest = score.copy()
    index = ContentIndex(score)
    common = index.shared(rest,starts,3)
    left = index.shared(rest,starts[::2],3)
    # Right voices before the second trigger have no such physical input.
    shifted = Counter({(t-starts[1],i,k):n for (t,i,k),n in rest.items() if n and t>=starts[1]})
    right = ContentIndex(shifted).shared(shifted,[s-starts[1] for s in starts[1::2]],3)
    if not common or not (left or right):
        return None
    bank = AlternatingBank(common,left,right)
    used = bank.expand(starts)
    if not used<=score:
        raise ValueError('alternating voices double-spent an event')
    return bank,score-used
