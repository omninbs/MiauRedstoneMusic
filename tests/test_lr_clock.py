"""Offline fixtures for the late finite divider; no server is started."""
import unittest
from miaunoteblock.fractal.logic import lr_clock, region_bus
from miaunoteblock.fractal.logic.physical import STONE, _support


def delay(s):
    return int(s.split('delay=')[1][0])


class ClockTests(unittest.TestCase):
    def test_tail_samples(self):
        for first in (561,1497,1529,1023,563,1146,1562):
            old, w = {}, {(0,0,0):STONE}
            region_bus.trunk(old, first)
            bus = lr_clock.trunk(w, first)
            self.assertLess(len(_support(w)), len(_support(old)))
            region_bus.tap(w,bus,14,first)
            self.assertEqual(bus['root_tick'], first-10)
            self.assertEqual(bus['taps'][0]['first'], first)
            self.assertEqual(set(p for p,s in w.items() if 'bulb' in s),
                             {(x,y,z) for x,y,z,_ in bus['bulb_edges']})
            count = bus['clock_count']
            self.assertEqual(len(bus['bulb_edges']),count.bit_length())
            for x,y,z,edges in bus['bulb_edges']:
                lit = 'lit=true' in w[x,y,z]
                initial = lit
                for run in (0,1):
                    for _, state in edges:
                        lit = not lit
                        self.assertEqual(lit, state ^ bool(run*len(edges)%2))
                self.assertEqual(lit,initial)
                self.assertFalse(initial)
                self.assertTrue(edges)
                self.assertFalse(edges[-1][1])
            output_delay=sum(delay(s) for (u,v,q),s in w.items() if 'repeater' in s and
                             (u==15 and 18<q<30 and q!=24 or u>=1 and 16<=q<=18))
            self.assertEqual(38+output_delay+(count-1)*bus['clock_period'],first)

    def test_budget(self):
        for first in range(400,2000):
            m=lr_clock.trunk({},first)
            self.assertGreater(m['clock_count'],1)

    def test_short(self):
        a,b={},{}
        self.assertFalse(lr_clock.trunk(a,200)['bulb_edges'])
        region_bus.trunk(b,200)
        self.assertEqual(a,b)
