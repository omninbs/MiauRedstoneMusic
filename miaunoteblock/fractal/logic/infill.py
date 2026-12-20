"""Fill the space above the delayed overflow lanes with a shared mid-song bank."""
from collections import Counter
from .frequent import local, roll, correlations, itemsets
from .tree_select import X, _fold, _ramp
from .physical import STONE, _put, _rep
from .reference_main import _wire


def middle(score, mined):
    """Rank lags by recurring attack pairs and zero-shift 2D correlation.

    Score the shortlist on actual uninterrupted runs remaining after all
    other banks, not the number of pairs in the original piano roll.
    """
    residual, opening, approach = mined[2], mined[5], mined[7]
    start = opening.start + 2*opening.gap
    stop = approach.start
    region = Counter({p:n for p,n in residual.items() if start<=p[0]<stop})
    if not region: raise ValueError('empty middle')
    votes = Counter()
    for times in itemsets(roll(region), 2).values():
        ordered=sorted(times)
        for j,t in enumerate(ordered):
            for other in ordered[j+1:]:
                if other-t>360: break
                votes[other-t]+=1
    corr = dict(correlations(region,360,(-1,0,1)))
    gaps = sorted(range(32,min(361,stop-start)),
                  key=lambda g: (votes[g]+corr[g,0],corr[g,0]), reverse=True)[:24]
    attacks=set(roll(score))
    choices=[]
    for gap in gaps:
        bank=local(region,attacks,0,gap,stop-gap)
        if bank.notes and max(r.total() for r in roll(bank.notes).values())<=6:
            choices.append(bank)
    if not choices: raise ValueError('no continuous two-track phrase')
    best=max(choices,key=lambda b:(b.notes.total(),-b.gap))
    if not best.expanded()<=residual: raise ValueError('overlapping allocation')
    audit=dict(window=[start,stop],runs=best.runs,gap=best.gap,
               gains={b.gap:b.notes.total() for b in choices},
               spectrum={g:[corr[g,d] for d in (-1,0,1)] for g in gaps})
    return best,audit


def feed(w,gap):
    """Tap at z=4 (rt 2), split at y=9 and climb together to y=31.
    The later pulse must not reach the root or the intro bank.
    """
    z=4
    _put(w,(X+1,0,z),_rep('west'))
    for y in range(10):
        x=X+2+y%2
        _put(w,(x,y-1,z),'minecraft:glass')
        up=('west' if y%2 else 'east') if y<9 else None
        _put(w,(x,y,z),_wire('east','west',up=up))
    _put(w,(X+4,9,z),_rep('west'))
    for q in range(4,9):
        _put(w,(X+5,9,q),STONE if q%2==0 else _rep('north'))
    folded={}
    _fold(folded,4,6,gap+1,1,1)
    for (x,y,q),s in folded.items(): _put(w,(x+5,y+9,q),s)
    # Return on the outside of the overflow bank. Its input bus occupies
    # x=-2 at y=18 and the main bus crosses the same column at y=24.
    for x in range(X+1,X+5): _put(w,(x,9,8),_rep('east'))
    _put(w,(X,9,8),STONE)
    _put(w,(X,9,9),_rep('north'))
    _put(w,(X,9,10),STONE)
    climb={}
    _ramp(climb,10,22,dx=-2)
    for (x,y,q),s in climb.items(): _put(w,(x,y+9,q),s)
    _put(w,(-2,31,10),STONE)
    _put(w,(-2,31,9),_rep('south'))
    _put(w,(-2,31,8),STONE)
    _put(w,(-1,31,8),_rep('west'))
    return (0,31,8),16
