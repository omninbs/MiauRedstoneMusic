from collections import Counter
from math import prod
import unittest

from miaunoteblock.fractal.logic import dense_main, packed_main
from miaunoteblock.fractal.render import world_bounds


class DenseMainTests(unittest.TestCase):
    def test_launch_and_volume(self):
        events = Counter({(t, 3, 42): 17 for t in range(19, 160, 2)})
        sites, prior = [], []
        old, lead, stats = packed_main.build_main(events, 28, 14, sites=prior)
        new, delay, dense = dense_main.build_main(events, 28, 14, sites=sites)
        self.assertEqual(lead, delay)
        for z in (-2, -1, 0):
            self.assertEqual(old[0,0,z], new[0,0,z])
        self.assertEqual(dense['triples'], stats['triples'])
        self.assertEqual(len(sites), sum(events.values()))
        for (x,y,z,t), (a,b,c,u) in zip(sites, prior):
            self.assertEqual((x,y,t,new[x,y,z]),(a,b,u,old[a,b,c]))
            self.assertNotIn((x,y+1,z),new)
            self.assertEqual(new[x,y-1,z], old[a,b-1,c])
        self.assertLess(prod(world_bounds(new)['size']),prod(world_bounds(old)['size']))
        self.assertEqual(dense['blocks'],len(new))
        for sign in (-1,1):
            for z in (5,6,8,9):
                self.assertIn('delay=1',new[0,0,sign*z])
                self.assertIn((0,-1,sign*z),new)

    def test_empty_and_lead(self):
        for event in (Counter(),Counter({(0,0,33):3})):
            self.assertEqual(dense_main.build_main(event,8)[:2],packed_main.build_main(event,8)[:2])
        with self.assertRaisesRegex(ValueError, 'isolation'):
            dense_main.build_main(Counter({(0,0,33):18}),8,3)
