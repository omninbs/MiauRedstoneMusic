"""Bounded retrigger lanes using the existing hold-bank lock circuit."""
from collections import Counter
from dataclasses import dataclass

from .hold_bank import oscillator
from .physical import STONE, _put, _rep, _support
from .program import _line


@dataclass
class FiniteBank:
    # Each lane is (first tick, instrument, key, period, count).
    lanes: tuple

    def total(self):
        return sum(2 if p==1 else 1 for _,_,_,p,_ in self.lanes)

    def expand(self, starts):
        if list(starts) != [0]:
            raise ValueError('finite bank has one external launch')
        return Counter((t+j*p,i,k) for t,i,k,p,n in self.lanes for j in range(n))

    def required(self):
        return max(0,max(5*j+3+max(1,p//2)-t
                         for j,(t,i,k,p,n) in enumerate(self.lanes)))

    def emit(self, starts, delay):
        self.expand(starts)
        w,points,bulbs = {},[],[]
        for z in range(10*(len(self.lanes)-1)+1):
            _put(w,(0,0,z),STONE if z%2==0 else _rep('north'))
        for j,(t,i,k,p,n) in enumerate(self.lanes):
            if p not in (1,2,4,6,8) or n<6 or (p==1 and n%2==0):
                raise ValueError('unsupported oscillator timing')
            z = j*10
            wait = delay+t-z//2-2-max(1,p//2)
            if wait<1:
                raise ValueError('missing finite loop input isolation')
            x = _line(w,1,z,wait)
            _put(w,(x,0,z),STONE)
            oscillator(w,x,z,(i,k),n,p)
            bulbs.append((x,0,z+1))
            times = list(range(t,t+p*n,p))
            points.append((x,0,z+7,times[::2] if p==1 else times))
            if p==1:
                points.append((x+1,0,z+5,times[1::2]))
        return _support(w),points,dict(layout='finite',bulbs=bulbs,lanes=self.lanes)


def split_finite(score, max_lanes=4):
    """Find high-yield local runs. Long approaches cost a repeater every four rt."""
    options = []
    for t,i,k in sorted(score):
        for p in (1,2,4,6,8):
            if (t-p,i,k) in score:
                continue
            n = 1
            while n*p<=120 and (t+n*p,i,k) in score:
                n += 1
            if p==1 and n%2==0:
                n -= 1
            if n < 8:
                continue
            # Estimate approach and lock repeaters before paying for a new lane.
            saving = 3*n - 12 - (t+3)//4 - ((n-1)*p+3)//4
            if saving>0:
                options.append((-saving,t,i,k,p,n))
    rest = score.copy()
    lanes = []
    for _,t,i,k,p,n in sorted(options):
        events = [(t+j*p,i,k) for j in range(n)]
        while len(lanes)<max_lanes and all(rest[e]>0 for e in events):
            rest.subtract(events)
            lanes.append((t,i,k,p,n))
        if len(lanes)>=max_lanes:
            break
    return (FiniteBank(tuple(sorted(lanes))), +rest) if lanes else None
