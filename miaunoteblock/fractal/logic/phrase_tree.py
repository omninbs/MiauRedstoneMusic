"""Score-space scheduling. No lane length or return width in the search."""
from collections import Counter, defaultdict
from dataclasses import dataclass, field


@dataclass
class Segment:
    starts: tuple
    span: int
    local: Counter
    children: list = field(default_factory=list)
    branches: list = field(default_factory=list)

    def expand(self):
        body = self.local.copy()
        for child in self.children:
            body.update(child.expand())
        result = Counter()
        for start in self.starts:
            for (t,i,k),n in body.items():
                result[t+start,i,k] += n
        for branch in self.branches:
            result.update(branch['events'])
        return result

    def describe(self):
        return dict(starts=self.starts,span=self.span,local=self.local.total(),
                    branches=[dict(kind=b['kind'],events=list(b['events'].elements())) for b in self.branches],
                    children=[c.describe() for c in self.children])


def candidates(events, minimum, *, blocked=()):
    # Index identical attacks by tone, then follow each diagonal across
    # the union of both attack grids. Rare substitutions stay in the parent.
    rows=defaultdict(Counter)
    for (t,i,k),n in events.items(): rows[t][i,k]=n
    ticks=sorted(rows)
    if len(ticks)<2*minimum: return
    masks=defaultdict(int)
    for t,row in rows.items():
        for key in row: masks[key]|=1<<t
    from heapq import nlargest
    peaks=nlargest(96,((sum((bits & (bits>>g)).bit_count() for bits in masks.values()),g)
                        for g in range(16,ticks[-1]-ticks[0]+1)))
    for hits,g in peaks:
        if hits<minimum: break
        seq=[]
        for t in sorted(set(ticks)|{u-g for u in ticks}):
            if t<ticks[0] or t+g>ticks[-1]: continue
            a,b=rows.get(t,Counter()),rows.get(t+g,Counter())
            common=a&b
            seq.append((t,common,common.total(),(a-common).total()+(b-common).total()))
        # One bounded window per ending attack. A variation consumes credit;
        # never bridge a long sequence of unrelated notes.
        left=shared=diff=matched=0
        # A previous sibling owns both complete intervals. Removing its
        # notes does not turn the missing bars into a shared rest.
        cuts=sorted({t-shift for lo,hi in blocked for t in (lo,hi) for shift in (0,g)})
        cut=0
        for j,(end,chord,n,d) in enumerate(seq):
            while cut<len(cuts) and cuts[cut]<=end:
                left=j; shared=diff=matched=0
                cut+=1
            shared+=n; diff+=d; matched+=bool(n)
            if not n and j and not seq[j-1][2]:
                left=j+1; shared=diff=matched=0; continue
            while left<=j and (end-seq[left][0]>=g or not seq[left][2] or diff>max(2,shared//4)):
                _,_,m,e=seq[left]; shared-=m; diff-=e; matched-=bool(m); left+=1
            if n and matched>=minimum:
                start=seq[left][0]
                yield (shared*8-diff*3+matched*2,matched,-g),start,end,g


def decompose(events, length, *, depth=3, siblings=3, minimum=12):
    def visit(body,span,starts,level):
        node=Segment(starts,span,body.copy())
        if level>=depth: return node
        occupied=[]
        for _ in range(siblings):
            winner=max(candidates(node.local,minimum,blocked=occupied),default=None)
            if not winner: break
            _,a,end,g=winner
            group=Counter(); variations=[]
            for offset in (0,g):
                part=Counter({(t-a-offset,i,k):n for (t,i,k),n in node.local.items() if a+offset<=t<=end+offset})
                variations.append(part)
            group=variations[0]&variations[1]
            child=visit(group,end-a+1,(a,a+g),level+1)
            for start,part in zip(child.starts,variations):
                for (t,i,k),n in part.items(): del node.local[t+start,i,k]
                for (t,i,k),n in (part-group).items():
                    kind='front' if not t else 'rear' if t==end-a else 'middle'
                    child.branches.append(dict(kind=kind,events=Counter({(t+start,i,k):n})))
            occupied.extend((s,s+child.span) for s in child.starts)
            node.children.append(child)
        return node
    root=visit(events,length,(0,),0)
    if root.expand()!=events: raise ValueError('tree lost events')
    return root
