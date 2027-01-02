"""Physical resource and timing invariants for shared replay banks."""
from collections import Counter
import re
import unittest

from miaunoteblock.fractal.logic.infill import clock_feed
from miaunoteblock.fractal.logic.joint_lr import expand
from miaunoteblock.fractal.logic.multi_lr import _spines
from miaunoteblock.fractal.logic.phase_lr import relink
from miaunoteblock.fractal.logic.physical import _rep


class ReplayClockTests(unittest.TestCase):
    def test_single_wait_then_pair(self):
        for gap in (80,192):
            w,edges = {},[]
            shift,data = clock_feed(w,gap,972,21,edges)
            clock = data['clock']
            self.assertEqual(shift+21,14+clock['delay']+15+3)
            self.assertEqual(shift+16,972)
            self.assertEqual(len(edges),clock['cycles'].bit_length()-1)
            self.assertEqual(data['replay_gap'],gap)
            self.assertEqual(w[-2,35,11],_rep('north'))
            folded = [s for (x,y,z),s in w.items() if x>-2 and y==35 and 10<=z<=12]
            delays = [int(re.search(r'delay=(\d)',s)[1]) for s in folded if 'repeater[' in s]
            self.assertEqual(sum(delays),gap+1)
            self.assertLess(sum('repeater[' in s for s in w.values()),clock['delay']//4)

    def test_short_lead_does_not_place_partial_divider(self):
        world = {}
        with self.assertRaises(ValueError):
            clock_feed(world,80,128,21,[])
        self.assertFalse(world)

    def test_spine_skips_only_unused_taps(self):
        for first in (0,2,4,14):
            a,b = {},{}
            for world,forward in ((a,False),(b,True)):
                world[-9,24,first] = _rep('west')
                world[-9,0,0] = _rep('west')
                _spines(world,[(-9,0,0),(-9,24,first)],forward=forward)
            def delay(w):
                return sum(int(re.search(r'delay=(\d)',s)[1]) for s in w.values() if 'repeater[' in s)
            self.assertEqual(delay(a),delay(b))
            if first>=4:
                self.assertEqual(len(a)-len(b),4)
            else:
                self.assertEqual(a,b)


class PairPackingTests(unittest.TestCase):
    def test_moves_duplicate_without_dropping_an_attack(self):
        pairs = Counter({(10,0,44):1,(20,1,45):1})
        singles = Counter({(30,0,44):1,(10,3,42):1})
        parts = [(pairs,[0,10]),(singles,[0])]
        result = relink(parts)
        self.assertEqual(expand(parts),expand(result))
        self.assertEqual(result[0][0][20,0,44],1)
        self.assertEqual(result[1][0][10,0,44],1)
        self.assertEqual(pairs[10,0,44],1)
        self.assertEqual(singles[30,0,44],1)

    def test_no_swap_across_instruments_or_full_chords(self):
        for inst,load in ((1,1),(0,3)):
            parts = [(Counter({(10,0,44):1,(20,2,45):load}),[0,10]),
                     (Counter({(30,inst,44):1,(10,3,42):1}),[0])]
            self.assertEqual(relink(parts),parts)
