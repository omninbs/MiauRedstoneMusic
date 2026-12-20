"""Physical binary replay edges; merge the original and its delayed copy."""
from math import dist
from .physical import STONE,_put,_rep,_support
from .reference_main import build_main
from ..render import world_bounds


def compile_tree(root,width=40,layout='conveyor'):
    w={(-4,0,0):STONE,(-5,0,0):'minecraft:observer[facing=west,powered=false]',
       (-6,0,0):'minecraft:lever[face=wall,facing=west,powered=false]'}
    sites=[]; nodes=[]
    def put(x,z,s): _put(w,(x,0,z),s)
    def bank(node,z,arrival,starts):
        events=node.local.copy()
        for child in node.children:
            for b in child.branches: events.update(b['events'])
        if events:
            for x in range(-3,0): put(x,z,_rep('west'))
            points=[]
            kw={} if layout=='conveyor' else dict(layout=layout)
            blocks,_,stats=build_main(events,width,24-arrival-3,sites=points,**kw)
            for (x,y,q),s in blocks.items(): _put(w,(x,y,z+q),s)
            for x,y,q,t in points: sites.append([x,y,z+q,[u+t[0] for u in starts]])
        nodes.append(dict(z=z,arrival=arrival,starts=starts,span=node.span))
        if not node.children: return
        if len(node.children)>(2 if node is root else 1): raise ValueError('port fanout exceeded')
        edge(node.children[0],z,arrival,starts)
        if len(node.children)==2:
            # Reflect the placement frame so the second tap leaves toward -Z.
            def reflect():
                mirrored={(x,y,-q):s.replace('north','TEMP').replace('south','north').replace('TEMP','south') for (x,y,q),s in w.items()}
                w.clear(); w.update(mirrored)
                for p in sites: p[2]*=-1
                for port in nodes: port['z']*=-1
            reflect()
            edge(node.children[1],0,arrival,starts)
            reflect()
    def edge(child,z,arrival,starts):
        a,b=child.starts; gap=b-a
        # Place the next bank clear of the current bank and its return turns.
        step=max(12,2*((max(q for x,y,q in w)-z+12)//2))
        for q in range(z+2,z+step-3,2):
            put(-4,q-1,_rep('north'));put(-4,q,STONE)
        end=z+step; split=end-4
        # Two directed paths share only their split and merge conductors.
        for q in range(split+1,end): put(-4,q,_rep('north'))
        put(-4,end,STONE)
        # Tile narrow four-block U turns across the unused side of the fan.
        # Each pair contributes two horizontal runs and three vertical diodes.
        pairs=min((step-2)//4,max(1,(gap+127)//128))
        n=max(2,(gap+3+8*pairs-1)//(8*pairs))
        corner=-5-n
        path=[]
        # Add folds *before* the original U; the inner corner is isolated
        # from the fan by one diode on both entry and exit.
        if pairs>1:
            path.append((-5,split,'east'))
            put(-6,split,STONE)
            for j in range(pairs-1):
                q=split-4*j
                far=-7-n
                path.extend((x,q,'east') for x in range(-7,far,-1))
                put(far,q,STONE);put(far,q-2,STONE)
                path.append((far,q-1,'south'))
                path.extend((x,q-2,'west') for x in range(far+1,-6))
                put(-6,q-2,STONE);put(-6,q-4,STONE)
                path.append((-6,q-3,'south'))
            q=split-4*(pairs-1)
            corner=-9-n
            path.extend((x,q,'east') for x in range(-7,corner,-1))
        else:
            q=split
            path.extend((x,q,'east') for x in range(-5,corner,-1))
        put(corner,q,STONE);put(corner,end,STONE)
        path.extend((corner,r,'north') for r in range(q+1,end))
        path.extend((x,end,'west') for x in range(corner+1,-4))
        extra=gap+3-len(path)
        for x,q,d in path:
            add=min(3,extra);extra-=add;put(x,q,_rep(d,1+add))
        assert extra==0
        bank(child,end,arrival+step//2+1-a,[u+v for u in starts for v in (a,b)])
    bank(root,0,0,[0]);_support(w)
    ear=tuple((max(p[i] for p in sites)+min(p[i] for p in sites))/2 for i in range(3))
    return w,dict(tree=root.describe(),ports=nodes,ear=ear,radius=max(dist(ear,p[:3]) for p in sites),
                  size=world_bounds(w)['size'],blocks=len(w),sites=sites,bulbs=[],length=root.span,
                  notes=root.expand().total(),lever=(-6,0,0),sound_lead_gt=49,layout=layout)
