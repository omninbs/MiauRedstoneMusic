"""Full-lag exact piano-roll correlation and contiguous phrase extraction."""
from collections import defaultdict, Counter


def diagonals(cols, stop):
    # Each (instrument,pitch,copy) is a binary channel. Process one
    # time displacement at a time; no dense score-by-score matrix.
    voices=defaultdict(int)
    for t,row in cols.items():
        if 0<=t<stop:
            for tone,n in row.items():
                for copy in range(n): voices[tone,copy] |= 1<<t
    for gap in range(1,stop):
        hits=Counter()
        for bits in voices.values():
            overlap=bits & (bits>>gap)
            while overlap:
                bit=overlap & -overlap
                hits[bit.bit_length()-1]+=1
                overlap-=bit
        if hits: yield gap,hits


def regions(cols,stop):
    prefix=[0]
    for t in range(stop): prefix.append(prefix[-1]+bool(cols.get(t)))
    for gap,hits in diagonals(cols,stop):
        # The single U turn can only route periods up to 400 rt.
        if not 32<=gap<=400: continue
        ticks=sorted(hits); end=score=0
        for j,t in enumerate(ticks):
            while end<len(ticks) and ticks[end]-t<min(gap-1,104) and end-j<22:
                u=ticks[end]
                if end>j:
                    prev=ticks[end-1]
                    if (u-prev>8 or prefix[u]!=prefix[prev+1] or
                            prefix[u+gap]!=prefix[prev+gap+1]): break
                score+=min(3,hits[u]);end+=1
            if end-j>=4: yield score,t-1,gap
            score-=min(3,hits[t])


def phrase(cols,first,end,gap):
    """Break at mismatched attacks, keep matching rests and whole chords."""
    best=[]; rank=0; run=[]; score=0; x=3; last=first
    for t in range(first+1,end):
        a,b=cols.get(t,Counter()),cols.get(t+gap,Counter())
        common=a&b
        # Consumed attacks retain their keys with count zero. They are not
        # rests: a second extraction must not splice across the original beat.
        if (not common and (a or b)) or t-last>8:
            run=[];score=0;x=3;last=first
        if not common: continue
        pos=x+(t-last+3)//4
        if pos>48: break
        n=min(2 if pos==(gap+7)//8+1 else 3,sum(common.values()))
        freed=sum((sum(row.values())+2)%3<n for row in (a,b))
        score+=4*n+2*freed+(a==b)-2*((t-last-1)//4 if run else 0)
        x=pos+1;last=t
        run.append((t,common))
        if len(run)>=4 and score>rank: rank=score;best=run.copy()
    return best
