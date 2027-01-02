import unittest
from collections import Counter

from miaunoteblock.fractal.logic.branch_bank import BranchBank
from miaunoteblock.fractal.logic.compact_main import build_main
from miaunoteblock.fractal.logic.content_lr import ContentIndex, common_links, linked_ports
from miaunoteblock.fractal.logic.dense_score import compact_tracks
from miaunoteblock.fractal.logic.joint_lr import expand, joint_allocation
from miaunoteblock.fractal.logic.physical import _nb


class PhaseTests(unittest.TestCase):
    def test_copy_links_ignore_stretch_and_insertions(self):
        def links(ticks):
            score = Counter({(ticks[0],1,40):2,(ticks[0],3,40):1,
                             (ticks[1],1,40):1,(ticks[2],0,40):1,
                             (ticks[3],1,40):2})
            return list(common_links(ContentIndex(score))),linked_ports(score,[])
        a,votes = links([0,1,2,10])
        b,other = links([8,308,901,992])
        self.assertEqual(a,b)
        self.assertEqual(a,[(0,1,(1,40),0),(1,3,(1,40),0),(0,3,(1,40),1)])
        self.assertEqual(votes,{9:1,10:1})
        self.assertEqual(other,{300:1,684:1,984:1})

    def test_actual_pickup_and_upper_turn(self):
        # Adjacent attacks on different tracks, then a chord across the fan.
        tracks = [[(2,[(0,33)]),(33,[(1,35)]*3)],[(3,[(1,34)]),(33,[(2,44)])]]
        for row in tracks:
            row.extend((t,[(0,34)]) for t in range(34,130))
        score = Counter((t,i,k) for row in tracks for t,c in row for i,k in c)
        points = []
        w,_,m = build_main(score,20,4,sites=points,layer_pitch=3,tracks=tracks,
                           tight_fan=True,shared_pickup=True,overhang=6)
        self.assertEqual(m['pickup_boxes'],2)
        self.assertTrue(any(x<0 for x,y,z in w))
        self.assertEqual(Counter((t,w[x,y,z]) for x,y,z,(t,) in points),
                         Counter((t,_nb((i,k))) for t,i,k in score.elements()))
        self.assertTrue(all((x,y+1,z) not in w for x,y,z,_ in points))

    def test_dark_gray_low_input(self):
        voices = tuple(Counter({(0,0,k):1}) for k in (40,41,42))
        b = BranchBank(voices,('prefix','prefix'),clock=True,gray=True)
        for n in (8,16,32):
            calls = [64*j for j in range(n)]
            w,sites,info = b.emit(calls,b.required(calls),32)
            self.assertEqual(info['gray_codes'],[v for v in [0,1,3,2] for _ in range(n//4)])
            self.assertEqual([p[3] for p in sites],[calls,calls[:n//2],calls[:n//4]])
            for (x,y,z),gate in zip(info['gray_readers'],info['gates']):
                self.assertEqual(gate,(x+1,y,z))
                self.assertIn('mode=compare',w[x,y,z])
                self.assertIn('mode=subtract',w[gate])
            self.assertTrue(all('lit=false' in w[p] for p in info['bulbs'][-n.bit_length()+1:]))

    def test_incomplete_gray_cycle(self):
        b = BranchBank((Counter({(0,1,34):1}),)*2,('prefix',),clock=True,gray=True)
        with self.assertRaises(ValueError):
            b.emit([0,50,100,150],30,32)

    def test_taper_preserves_duplicates(self):
        try:
            import highspy
        except ImportError:
            self.skipTest('optional HiGHS')
        body = Counter({(0,0,34):4,(20,0,34):4})
        parts = [(body,[0,10]),(Counter({(0,1,35):1}),[0])]
        score = expand(parts)
        result = joint_allocation(score,parts,taper={0:10},ends=[20,30])
        self.assertEqual(expand(result),score)
        self.assertEqual(result[0][0][20,0,34],3)
        self.assertEqual(result[0][0][0,0,34],4)
        self.assertEqual(len(compact_tracks(result[0][0])),2)
