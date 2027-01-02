"""Sparse chord index. Only the lowering pass inspects the original clock."""
from collections import Counter, defaultdict
from dataclasses import dataclass
from itertools import accumulate


def _suffixes(seq):
    """Prefix doubling with equality on tuples, followed by Kasai LCP."""
    n = len(seq)
    ranks = {v:j for j,v in enumerate(sorted(set(seq)))}
    order = list(range(n))
    rank = [ranks[v] for v in seq]
    step = 1
    while step < n:
        keys = [(v,rank[j+step] if j+step<n else -1) for j,v in enumerate(rank)]
        order.sort(key=keys.__getitem__)
        rank[order[0]] = 0
        for a,b in zip(order,order[1:]):
            rank[b] = rank[a] + (keys[a]!=keys[b])
        if rank[order[-1]] == n-1:
            break
        step *= 2
    common = [0]*n
    h = 0
    for i,r in enumerate(rank):
        if not r:
            h = 0
            continue
        j = order[r-1]
        while i+h<n and j+h<n and seq[i+h]==seq[j+h]:
            h += 1
        common[r] = h
        h = max(0,h-1)
    return order,common


@dataclass(frozen=True)
class Repeat:
    # Half-open interval in suffix order. All prefixes down to the parent's
    # depth are implicit. Materialize occurrences only for requested groups.
    lo: int
    hi: int
    depth: int
    saving: int


class ContentIndex:
    def __init__(self, score):
        chords = defaultdict(Counter)
        for (tick,i,k),n in score.items():
            if n>0:
                chords[tick][i,k] += n
        self.ticks = tuple(sorted(chords))
        self.tokens = tuple(tuple(sorted(chords[t].items())) for t in self.ticks)
        self.order, self.lcp = _suffixes(self.tokens)
        self.postings = defaultdict(list)
        for j,token in enumerate(self.tokens):
            for tone,n in token:
                self.postings[tone].append((j,n))

    def repeats(self):
        """All branching suffix intervals including nested/overlapping hits."""
        return self._intervals(self.order,self.lcp)

    def _intervals(self, order, lcp):
        sums = [0,*accumulate(sum(n for _,n in c) for c in self.tokens)]
        stack = []
        for right,d in enumerate([*lcp,0]):
            left = right-1
            while stack and stack[-1][1]>d:
                left,depth = stack.pop()
                p = order[left]
                yield Repeat(left,right,depth,(sums[p+depth]-sums[p])*(right-left-1))
            if d and (not stack or stack[-1][1]<d):
                stack.append((left,d))

    def locate(self, pattern):
        """All exact starts in attack order, even inside longer repeats."""
        pattern = tuple(pattern)
        if not pattern:
            return []
        def bound(upper):
            a,b = 0,len(self.order)
            while a<b:
                mid = (a+b)//2
                p = self.order[mid]
                key = self.tokens[p:p+len(pattern)]
                if key<pattern or (upper and key==pattern):
                    a = mid+1
                else:
                    b = mid
            return a
        return sorted(self.order[bound(False):bound(True)])

    def common_attacks(self):
        """All forward chord intersections in attack order, without a clock.

        Each pair is a possible part of an ordered common voice, including
        isolated chords separated by insertions. Do not consume copies here:
        different physical ports can compete for the same pair.
        """
        from bisect import bisect_right
        for left,token in enumerate(self.tokens):
            shared = defaultdict(list)
            for tone,n in token:
                postings = self.postings[tone]
                first = bisect_right(postings,(left,n))
                for j in range(first,len(postings)):
                    right,m = postings[j]
                    shared[right].append((tone,min(n,m)))
            for right in sorted(shared):
                yield left,right,tuple(shared[right])

    def matches(self, other):
        """Weighted monotone alignment of common tones, with free insertions.

        The Fenwick tree stores the most shared notes up to each right-hand
        attack. Process ties backwards so a chord cannot be matched twice.
        Returned indices deliberately carry no timing.
        """
        best = [(0,-1)]*(len(other.tokens)+1)
        paths = []
        def query(j):
            result = (0,-1)
            while j:
                if best[j][0]>result[0]:
                    result = best[j]
                j -= j & -j
            return result
        for i,chord in enumerate(self.tokens):
            weights = Counter()
            for tone,n in chord:
                for j,m in other.postings.get(tone,()):
                    weights[j] += min(n,m)
            for j in sorted(weights,reverse=True):
                value,prev = query(j)
                value += weights[j]
                if query(j+1)[0]>=value:
                    continue
                paths.append((i,j,prev))
                p = j+1
                while p<len(best):
                    if best[p][0]<value:
                        best[p] = value,len(paths)-1
                    p += p & -p
        out = []
        _,p = query(len(other.tokens))
        while p>=0:
            i,j,p = paths[p]
            out.append((i,j,Counter(dict(self.tokens[i])) & Counter(dict(other.tokens[j]))))
        return out[::-1]

    def physical_groups(self, repeat):
        """Equal chords with unequal rhythms must use separate hardware."""
        groups = defaultdict(list)
        for p in self.order[repeat.lo:repeat.hi]:
            times = self.ticks[p:p+repeat.depth]
            groups[tuple(t-times[0] for t in times)].append(p)
        for indices in groups.values():
            if len(indices)>1:
                yield sorted(indices)

    def routable_repeats(self):
        """Refine equal words for wiring, retaining implicit shared prefixes.

        ABC/ABC can share AB even when C has moved. Interleave tagged gaps
        only here, after indexing content. LCP may end on a gap, which never
        adds a note or extends an occupied range.
        """
        keys = []
        for j,token in enumerate(self.tokens):
            if j:
                keys.append((1,self.ticks[j]-self.ticks[j-1]))
            keys.append((0,token))
        order,lcp = _suffixes(keys)
        size = len(self.tokens)
        order = [p//2 for p in order[:size]]
        depths = [(d+1)//2 for d in lcp[:size]]
        return order,self._intervals(order,depths)

    def shared(self, rest, starts, capacity, *, prefer_ends=False, occupied=None):
        """Lower partial chords onto existing ports, consuming each copy once.

        A terminal tone gets priority over one which could also start another
        call. No interval is reserved: inserted chords and differences remain
        available to any other branch, including at that same attack.
        """
        if not starts or starts[0]!=0 or any(b<=a for a,b in zip(starts,starts[1:])):
            raise ValueError('expected strictly increasing calls from zero')
        body = Counter()
        following = starts[-1]+starts[1] if len(starts)>1 else 0
        for t,token in zip(self.ticks,self.tokens):
            room = max(0,capacity-(occupied[t] if occupied else 0))
            if prefer_ends:
                token = sorted(token,key=lambda item:rest[t+following,*item[0]])
            for (i,k),_ in token:
                if not room:
                    break
                if not rest[t,i,k]:
                    continue
                n = min(room,*(rest[t+u,i,k] for u in starts))
                if n:
                    body[t,i,k] = n
                    room -= n
                    for u in starts:
                        rest[t+u,i,k] -= n
        return body


def exact_modules(score, max_modules):
    """Allocate by attainable savings. Nested occurrences share capacity."""
    from heapq import heappush, heappop
    index = ContentIndex(score)
    available = [True]*len(index.tokens)
    modules = []
    rest = score.copy()
    queue = []
    order,repeats = index.routable_repeats()
    for j,rep in enumerate(repeats):
        heappush(queue,(-rep.saving,j,rep))
    while queue and len(modules)<max_modules and rest:
        negative,j,rep = heappop(queue)
        group = sorted(order[rep.lo:rep.hi])
        chosen = []
        end = -1
        for p in group:
            if p<end or (chosen and index.ticks[p]-index.ticks[chosen[-1]]<9):
                continue
            if available[p] and all(available[p:p+rep.depth]):
                chosen.append(p)
                end = p+rep.depth
        if len(chosen)<2:
            continue
        saving = rep.saving//(rep.hi-rep.lo-1)*(len(chosen)-1)
        if saving < -negative:
            heappush(queue,(-saving,j,rep))
            continue
        first = chosen[0]
        starts = [index.ticks[p]-index.ticks[first] for p in chosen]
        body = Counter({(index.ticks[q],*tone):n for q in range(first,first+rep.depth)
                        for tone,n in index.tokens[q]})
        for p in chosen:
            available[p:p+rep.depth] = [False]*rep.depth
            for q in range(p,p+rep.depth):
                for tone,_ in index.tokens[q]:
                    del rest[index.ticks[q],*tone]
        modules.append((body,starts))
    if rest:
        modules.append((rest,[0]))
    return modules


def align_phrases(left, right):
    """Split a pair into shared rails and two differences, including empty ones.

    An insertion that shifts attacks introduces another entry offset. Sounding
    the entire matched subsequence at a single offset would lose that edit.
    """
    a,b = ContentIndex(left),ContentIndex(right)
    l,r = left.copy(),right.copy()
    rails = defaultdict(Counter)
    for i,j,chord in a.matches(b):
        x,y = a.ticks[i],b.ticks[j]
        for (inst,key),count in chord.items():
            rails[y-x][x,inst,key] += count
            l[x,inst,key] -= count
            r[y,inst,key] -= count
    return dict(rails),+l,+r


def _align_chains(index, hits):
    """Link individual tone copies across edits, without consulting the clock."""
    live = {}
    previous = None
    for a,b in zip(hits,[*hits[1:],len(index.tokens)]):
        # Local indices are attack ordinals. Original ticks are restored
        # only after the cross-phrase correspondences have been decided.
        part = ContentIndex(Counter({(j,*tone):n for j in range(a,b)
                                     for tone,n in index.tokens[j]}))
        if previous is not None:
            following = {}
            for i,j,chord in previous.matches(part):
                x,y = previous.ticks[i],part.ticks[j]
                for tone,n in chord.items():
                    for copy in range(n):
                        path = live.pop((x,tone,copy),None)
                        if path is None:
                            path = [x]
                        path.append(y)
                        following[y,tone,copy] = path
            yield previous.tokens!=part.tokens,following,tuple(live.values())
            live = following
        previous = part
    if live:
        yield False,{},tuple(live.values())


def _nominate(ports, index, hits, weight):
    """Separate retrigger conflicts only when mapping attacks to hardware."""
    from heapq import heappop, heappush
    lanes = []
    for j in hits:
        tick = index.ticks[j]
        lane = heappop(lanes)[1] if lanes and lanes[0][0]+9<=tick else []
        lane.append(tick)
        heappush(lanes,(tick,lane))
    for _,lane in lanes:
        if len(lane)>1:
            ports[tuple(t-lane[0] for t in lane)] += weight*(len(lane)-1)


def content_ports(score, ports=None):
    """Propose physical entries from recurring chords and voice landmarks.

    The next occurrence of the same chord marks an alternative boundary.
    Compare successive phrases of unequal size. Single attacks, inserted
    material and pickups still participate via their own posting lists.
    """
    voices = defaultdict(Counter)
    for p,n in score.items():
        voices[p[1]][p] = n
    votes = Counter()
    exact = aligned = 0
    for stream in [score,*voices.values()]:
        index = ContentIndex(stream)
        groups = defaultdict(list)
        for p,token in enumerate(index.tokens):
            groups[token].append(p)
        exact += sum(1 for _ in index.repeats())
        for token,indices in groups.items():
            if len(indices)<2:
                continue
            if ports is not None:
                _nominate(ports,index,indices,sum(n for _,n in token))
            for a,b in zip(indices,indices[1:]):
                votes[index.ticks[b]-index.ticks[a]] += sum(n for _,n in token)
        # Bound the number of alignment jobs, never the size of a phrase.
        # Choose landmarks by possible box savings. A candidate pair spans
        # from one occurrence to its successor and then to the next or EOF.
        landmarks = sorted((hits for hits in groups.values() if len(hits)>1),
                           key=lambda hits:-len(hits)*sum(n for _,n in index.tokens[hits[0]]))
        for hits in landmarks[:2]:
            for edited,paths,done in _align_chains(index,hits):
                if edited:
                    aligned += 1
                    for path in paths.values():
                        votes[index.ticks[path[-1]]-index.ticks[path[-2]]] += 1
                if ports is not None:
                    for path in done:
                        _nominate(ports,index,path,1)
    return votes,dict(repeat_intervals=exact,aligned_variants=aligned)


def content_plans(index, score, ports, max_banks=8):
    """Independent proposals. A bank can have any number of irregular calls."""
    if max_banks<1:
        return
    calls = [list(s) for s,_ in ports.most_common(max_banks)]
    if not calls:
        return
    # The physical search budget limits the number of independent inputs.
    # A single input can already realize an entire family of variants.
    for count in sorted({1,len(calls)}):
        for rows in (1,3):
            yield allocate(index,score,calls[:count],[rows]*count)


def common_links(index):
    """Follow each unison copy across changes of harmony and insertions.

    Only ordinal positions appear in the result. A thinning chord keeps
    earlier copies live for a later recurrence of the thicker voicing.
    """
    for tone,posts in index.postings.items():
        previous = {}
        for pos,n in posts:
            for copy in range(n):
                if copy in previous:
                    yield previous[copy],pos,tone,copy
                previous[copy] = pos


def linked_ports(rest, existing):
    """Lower the residual copy links to retriggerable pairs after matching."""
    index = ContentIndex(rest)
    used = {tuple(s) for _,s in existing}
    votes = Counter()
    for a,b,_,_ in common_links(index):
        gap = index.ticks[b]-index.ticks[a]
        if gap>=9 and (0,gap) not in used:
            votes[gap] += 1
    return votes


def classify(score, modules):
    """Partition physical boxes by equality of their full source chords."""
    index = ContentIndex(score)
    chords = dict(zip(index.ticks,index.tokens))
    exact = partial = single = 0
    for body,starts in modules:
        if len(starts)==1:
            single += body.total()
            continue
        for (t,i,k),n in body.items():
            if all(chords[t+u]==chords[t] for u in starts):
                exact += n
            else:
                partial += n
    return dict(equal_chord_boxes=exact,partial_chord_boxes=partial,single_boxes=single)


def allocate(index, score, calls, limits):
    remaining = score.copy()
    modules = []
    for starts,rows in zip(calls,limits):
        body = index.shared(remaining,starts,3*rows,prefer_ends=True)
        if body:
            modules.append((body,starts))
    if +remaining:
        modules.append((+remaining,[0]))
    return modules
