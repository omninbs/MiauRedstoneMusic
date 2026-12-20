import unittest
from collections import Counter,defaultdict
from miaunoteblock.fractal.logic.region_bus import tail_match,trunk

class TailTests(unittest.TestCase):
    def test_late(self):
        c=defaultdict(Counter)
        for t in (10,200,1200,1580):
            for u in range(t,t+36): c[u][0,40]=1
        _,start,trial=tail_match(c,1616,2000)
        self.assertGreater(start,840)
        self.assertTrue(any(t>=1500 for x,y,z,ts,tone in trial[2] for t in ts))

    def test_long_route(self):
        for t in (841,1200,1700):
            w={};trunk(w,t)
            self.assertEqual(t-5,sum(int(s.split('delay=')[1][0]) for s in w.values() if 'repeater' in s))
