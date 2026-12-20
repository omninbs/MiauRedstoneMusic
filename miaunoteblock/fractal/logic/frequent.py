"""Frequent chord/attack patterns in a multiset piano roll (integer ticks)."""
from collections import Counter, defaultdict
from dataclasses import dataclass
from itertools import combinations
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


def local(score, attacks, start, gap, span, minimum=4):
    """Pack separated continuous runs on one shared two-rise port.
    Reserve both copies as we go, including when the two windows overlap.
    """
    if start<0 or gap<1 or span<1: raise ValueError('invalid window')
    rows=roll(score); body=Counter(); runs=[]; pending=[]
    def flush():
        if len(pending)>=minimum:
            runs.append([pending[0][0],pending[-1][0],len(pending)])
            for t,row in pending:
                for (i,k),n in row.items(): body[t-start,i,k]+=n
        else:
            for t,row in pending:
                rows[t].update(row); rows[t+gap].update(row)
        pending.clear()
    for t in range(start,start+span):
        if pending and t-pending[-1][0]>8: flush()
        common=rows[t]&rows[t+gap]
        if not common:
            if t in attacks or t+gap in attacks: flush()
            continue
        pending.append((t,common))
        rows[t].subtract(common); rows[t+gap].subtract(common)
    flush()
    return Bank(start,gap,body,runs)


def stagger(score, mined, capacity=9):
    """Mine the approach to the chorus, then split only the excess voices."""
    period,start,rest,parent,sub,first,late,audit=mined
    cut=min((t for t,row in roll(rest).items() if row.total()>capacity),default=None)
    if cut is None: raise ValueError('no excess voices')
    if not 80 <= start-cut <= 400: raise ValueError('approach outside fold budget')
    bank=local(rest,set(roll(score)),cut,period//2,period//2)
    if not bank.notes: raise ValueError('no continuous approach')
    main=Counter(); overflow=Counter(); used=Counter()
    for t,i,k in sorted((rest-bank.expanded()).elements()):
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
    # The first independent tap has a 2-fold delay line. Search the
    # opening before the four-pass root, not the denser late chorus.
    intro=Counter({p:n for p,n in rest.items() if p[0]<min(start,1024)})
    rows=roll(intro); patterns=itemsets(rows,2)
    peaks=Counter()
    for ts in patterns.values():
        for a,b in combinations(sorted(ts),2): peaks[b-a]+=1
    corr=dict(correlations(intro,min(480,start//2),(-1,0,1)))
    lags=sorted(range(64,min(480,start//2)+1),key=lambda g:peaks[g]+corr[g,0],reverse=True)[:16]
    if not lags: raise ValueError('no opening')
    trials=[local(intro,attacks,0,g,g) for g in lags]
    first=max(trials,key=lambda b:(b.notes.total()*16-b.gap//4,-b.gap))
    if not first.notes: raise ValueError('no frequent opening')
    rest-=first.expanded()
    # The split before the second doubling already carries two attacks.
    late=local(rest,attacks,start,period,min(3*period,length-start-period))
    if not late.notes: raise ValueError('empty split')
    rest-=late.expanded()
    audit=dict(patterns=len(patterns),spectrum={g:[corr[g,d] for d in (-1,0,1)] for g in lags},
               opening=first.runs,local=late.runs)
    return period,start,rest,parent,sub,first,late,audit
