"""Two deterministic arrivals from one tap. Neither fork drives its own input."""
from .physical import STONE, _put, _rep


def pair(w,z,gap):
    # Main pulse takes four ticks after the splitter. A folded second path
    # joins from the north. No output of the music row connects to this path.
    span=max(7,(gap+4+3)//8)
    cells=[(2,q,'south') for q in range(-1,-7,-1)]
    cells.extend((a,-7,'west') for a in range(3,span))
    cells.append((span,-6,'north'))
    cells.extend((a,-5,'east') for a in range(span-1,4,-1))
    cells.extend((4,q,'north') for q in range(-4,0))
    spare=gap+4-len(cells)
    if not 0<=spare<=3*len(cells): raise ValueError('route budget')
    for a,q in [(2,0),(2,-7),(span,-7),(span,-5),(4,-5)]:
        _put(w,(a,0,z+q),STONE)
    _put(w,(1,0,z),_rep('west',4))
    _put(w,(3,0,z),_rep('west',4))
    for a,q,facing in cells:
        d=min(3,spare);spare-=d
        _put(w,(a,0,z+q),_rep(facing,1+d))
