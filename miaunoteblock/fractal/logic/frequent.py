"""Frequent chord/attack patterns in a multiset piano roll (integer ticks)."""
from collections import Counter, defaultdict
from dataclasses import dataclass
from itertools import combinations
from .content_lr import ContentIndex
from .long_score import extract, search


def roll(score):
    rows = defaultdict(Counter)
    for (t,i,k),n in score.items():
        if n>0: rows[t][i,k] = n
    return rows


def correlations(score, limit, shifts=(0,)):
    """2-D autocorrelation. One bit plane per instrument and unison copy.
    Transposed hits are evidence only; physical reuse always requires shift 0.
    """
    masks = defaultdict(int)
    for (t,i,k),n in score.items():
        for j in range(n): masks[i,k,j] |= 1 << t
    for shift in shifts:
        pairs = [(bits,masks.get((i,k+shift,j),0)) for (i,k,j),bits in masks.items()]
        for gap in range(1,limit+1):
            yield (gap,shift),sum((a & (b>>gap)).bit_count() for a,b in pairs)


def itemsets(rows, support=3):
    """Vertical tidsets: frequent chord pairs and ordered attack pairs."""
    postings = defaultdict(set)
    prev = None
    for t in sorted(rows):
        for a,b in combinations(sorted(rows[t]),2): postings[0,a,b].add(t)
        if prev is not None and t-prev<=8:
            for a in rows[prev]:
                for b in rows[t]: postings[t-prev,a,b].add(prev)
        prev=t
    return {key:ts for key,ts in postings.items() if len(ts)>=support}


@dataclass
class Bank:
    start: int
    gap: int
    notes: Counter
    runs: list

    def expanded(self):
        out=Counter()
        for (t,i,k),n in self.notes.items():
            for u in (self.start,self.start+self.gap): out[t+u,i,k]+=n
        return out


def describe_runs(attacks, ticks, gap):
    """Describe consecutive attack indices after allocation. Keep singletons."""
    positions = {t:j for j,t in enumerate(sorted(attacks))}
    runs = []
    previous = None
    for t in sorted(ticks):
        pair = positions[t],positions[t+gap]
        if previous and pair==(previous[0]+1,previous[1]+1):
            runs[-1][1] = t
            runs[-1][2] += 1
        else:
            runs.append([t,t,1])
        previous = pair
    return runs


def local(score, attacks, start, gap, span):
    """Assign all shared copies supported by an already wired pair of taps."""
    if start<0 or gap<1 or span<1: raise ValueError('invalid port bounds')
    index = ContentIndex(score)
    available = Counter({p:n for p,n in score.items() if start<=p[0]<start+span+gap})
    shared = index.shared(available,[0,gap],score.total())
    body = Counter({(t-start,i,k):n for (t,i,k),n in shared.items()})
    return Bank(start,gap,body,describe_runs(attacks,roll(shared),gap))


def opening_port(rest, attacks, start):
    """Score every supported two-pass opening after ordinal content matching."""
    # The two-fold return has two endpoints, four legs and three turns.
    # Its delay is gap+3. Both passes must fit before the root starts.
    if start<12:
        raise ValueError('no opening')
    index = ContentIndex(rest)
    gains = Counter()
    pairs = 0
    for left,right,common in index.common_attacks():
        pairs += 1
        t,u = index.ticks[left],index.ticks[right]
        gap = u-t
        if gap+3>=9 and t<gap and 2*gap<=start:
            gains[gap] += sum(n for _,n in common)
    if not gains:
        raise ValueError('no frequent opening')
    gap = max(gains,key=lambda g:(gains[g]*16-g//4,-g))
    first = local(rest,attacks,0,gap,gap)
    if first.notes.total()!=gains[gap]:
        raise ValueError('opening allocation differs from content matches')
    return first,dict(matched_pairs=pairs,ports=len(gains),gap=gap)


def stagger(score, mined, capacity=9):
    """Mine the approach to the chorus, then split only the excess voices."""
    period,start,rest,parent,sub,first,late,audit=mined
    cut=min((t for t,row in roll(rest).items() if row.total()>capacity),default=None)
    if cut is None: raise ValueError('no excess voices')
    # The bypass spans eight rows with two end diodes and two legs.
    if start-cut-1<11: raise ValueError('approach outside fold budget')
    # The approach can also use copies already assigned to the late tap.
    # Give the narrower port first choice, then reallocate the late bank.
    attacks=set(roll(score))
    pool=rest+late.expanded() if late else rest
    bank=local(pool,attacks,cut,period//2,period//2)
    if not bank.notes: raise ValueError('no shared approach')
    remaining=pool-bank.expanded()
    if late:
        late=local(remaining,attacks,start,period,3*period)
        if not late.notes: raise ValueError('empty split')
        remaining-=late.expanded()
        audit=dict(audit,local=late.runs)
    main=Counter(); overflow=Counter(); used=Counter()
    for t,i,k in sorted(remaining.elements()):
        if used[t]<capacity: main[t,i,k]+=1
        else: overflow[t-cut,i,k]+=1
        used[t]+=1
    if not overflow: raise ValueError('no staggered voices')
    return (period,start,main,parent,sub,first,late,bank,overflow,
            dict(audit,approach=bank.runs,cut=cut,capacity=capacity))


def plan(score,length):
    period,start=search(score,length)
    rest,parent,sub=extract(score,period,start)
    attacks=set(roll(score))
    first,opening_audit=opening_port(rest,attacks,start)
    rest-=first.expanded()
    # The split before the second doubling already carries two attacks.
    late=local(rest,attacks,start,period,min(3*period,length-start-period))
    if not late.notes: raise ValueError('empty split')
    rest-=late.expanded()
    audit=dict(opening_port=opening_audit,opening=first.runs,local=late.runs)
    return period,start,rest,parent,sub,first,late,audit
