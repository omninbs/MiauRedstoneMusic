import unittest
from collections import Counter, defaultdict
from miaunoteblock.fractal.logic.region_bus import cluster

class ClusterTests(unittest.TestCase):
    def test_residual_and_phase(self):
        c=defaultdict(Counter)
        for t in range(120,181,2):
            for k in range(36,42):
                c[t][0,k]=c[t+128][0,k]=1
        original=Counter((t,tone) for t,row in c.items() for tone in row)
        plan=cluster(c,310,100)
        self.assertEqual(plan[2][1][5],plan[8][1][5])
        self.assertIn(plan[8][0]-plan[2][0],(3,6,9,12))
        used=Counter((t,tone) for _,fit in plan.values() for x,y,z,ticks,tone in fit[2] for t in ticks)
        self.assertFalse(used-original)
        self.assertEqual(original,Counter({(t,tone):n for t,row in c.items() for tone,n in row.items()}))

    def test_empty(self):
        self.assertIsNone(cluster(defaultdict(Counter),100,20))
