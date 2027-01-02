import unittest
from miaunoteblock.fractal.logic.edge_fold import compact,GLASS
from miaunoteblock.fractal.logic.joint_layout import FRAMES,beam,apply_plan
from miaunoteblock.fractal.logic.shared_delay import riser_waits
from miaunoteblock.fractal.logic.physical import _rep,STONE,_support
from miaunoteblock.fractal.logic.loop import _dust
from miaunoteblock.fractal.render import world_bounds


class JointLayoutTests(unittest.TestCase):
    def test_frame_round_trip(self):
        self.assertEqual(len(FRAMES),8)
        for frame in FRAMES:
            for p in ((1,-1,7),(-4,8,20)):
                self.assertEqual(frame.to_world(frame.to_local(p)),p)
            for s in (_rep('west',4),_dust(west='up',north='side'),
                      'minecraft:observer[facing=east,powered=false]'):
                self.assertEqual(frame.state(frame.state(s),True),s)

    def test_joint_credit_and_retaining_the_original(self):
        wait = dict(saved=39,diodes=21,boxes=0,touched={(0,0,0)})
        loop = dict(saved=-24,diodes=-7,boxes=6,touched={(3,0,0)})
        costly = dict(saved=-31,diodes=-9,boxes=9,touched={(6,0,0)})
        self.assertEqual(beam([loop]),[(0,0,0,())])
        plans = beam([loop,wait,costly])
        self.assertEqual(plans[0],(6,15,14,(1,0)))
        self.assertIn((0,39,21,(1,)),plans)
        self.assertIn((0,0,0,()),plans)
        self.assertFalse(any(2 in s[-1] for s in plans))
        loop['touched'] = {(0,0,1)}
        self.assertEqual(beam([loop,wait])[0],(0,39,21,(1,)))

    def test_join_disjoint_loops_without_reordering_sites(self):
        sites = [[i,0,1,[i,i+64]] for i in range(10)]
        world = {tuple(p[:3]):str(p[0]) for p in sites}
        voice = dict(boxes=10,blocks=10,calls=[0,64])
        meta = dict(routes=[dict(bank=dict(voices=[voice]))],sites=sites,
                    phase=dict(voices=[dict(boxes=10,calls=[0,64])]))
        ops = []
        for i in (0,5):
            old = {(j,0,1) for j in range(i,i+5)}
            new = [[i,0,k+2,[t+s for t in (0,64) for s in range(i+k,i+5,2)]] for k in (0,1)]
            ops.append(dict(delete=old,remove_sites=old,new_sites=new,voice=0,
                            add={tuple(r[:3]):'new' for r in new},start=i,
                            tap=(i,0,0),moves=[],length=5,saved=3))
        new_world,copy = apply_plan(world,meta,ops,(6,6,0,(0,1)))
        self.assertEqual(len(world),10)
        self.assertEqual(voice['boxes'],10)
        self.assertEqual(len(new_world),4)
        self.assertEqual([r[0] for r in copy['sites']],[0,0,5,5])
        self.assertEqual(len(copy['routes'][0]['bank']['voices'][0]['loops']),2)

    def test_shared_riser_preserves_deadline_and_rejects_side_lock(self):
        sites = []
        w = {}
        for z,n,t in ((0,22,18),(4,27,19)):
            w[0,0,z] = _dust(east='side',west='up')
            w[0,-1,z] = w[-1,0,z] = GLASS
            w[-1,1,z] = _dust(east='side',west='up')
            for i in range(1,n+1):
                w[i,0,z] = _rep('east',4)
            sites.append([n+1,0,z,[t,t+64]])
        _support(w)
        def candidates():
            return list(riser_waits(w,sites,dict(calls=[0,64])))
        op, = candidates()
        self.assertEqual((op['blocks'],op['repeaters']),(39,21))
        delay = sum(int(s.split('delay=')[1][0]) for s in op['add'].values() if 'repeater[' in s)
        self.assertEqual(delay,op['upper_end']-op['arrival'])
        self.assertNotIn((0,-1,0),op['add'])
        w[15,0,5] = _rep('north')
        self.assertFalse(candidates())
        del w[15,0,5]
        sites[0][-1].pop()
        self.assertFalse(candidates())

    def test_rotated_edge_and_partial_face_rollback(self):
        w = {}
        for x,h in ((2,-2),(1,-1),(0,0),(1,1),(2,1)):
            w[x,h,0] = _dust(east='side',west='up')
            w[x,h-1,0] = GLASS
        w[3,-2,0] = _rep('east',4)
        w[3,1,0] = _rep('west',4)
        _support(w)
        # Include enough existing depth for a sideways return.
        w[3,0,5] = 'minecraft:note_block'
        w[3,0,-5] = 'minecraft:note_block'
        for frame in FRAMES:
            trial = {frame.to_world(q):frame.state(s,True) for q,s in w.items()}
            log = compact(trial)
            self.assertEqual(log[0]['edits'][0]['kind'],'double')
            self.assertEqual(len(trial),len(w))
            self.assertEqual(world_bounds(trial)['volume'],world_bounds(w)['volume']//2)
        w[0,0,4] = 'minecraft:note_block'
        before = w.copy()
        self.assertFalse(compact(w))
        self.assertEqual(w,before)
