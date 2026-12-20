import unittest
from collections import Counter,defaultdict
from miaunoteblock.fractal.logic.region_bus import trunk,tap,next_patch

class BusTests(unittest.TestCase):
    def test_prefix_once(self):
        for t in (60,410,411,807,840):
            w={};bus=trunk(w,t)
            for z,first in [(14,t),(8,t+3),(2,t+15)]:
                tap(w,bus,z,first)
                delay=sum(int(s.split('delay=')[1][0]) for s in w.values() if 'repeater' in s)
                self.assertEqual(delay+4,first)

    def test_residual(self):
        c=defaultdict(Counter)
        for t in range(205,225):
            c[t][0,40]=c[t+128][0,40]=1
        self.assertTrue(next_patch(c,500,200))
        for row in c.values():row.clear()
        self.assertIsNone(next_patch(c,500,200))
