import unittest
from collections import Counter

from miaunoteblock.fractal.logic.shutter import (
    AlternatingBank,ShutterBank,alternatives,cost,inventory,shutter,optimize_tail)
from miaunoteblock.fractal.logic.physical import _note
from paper_lr_middle import fixture,LongReach


class ShutterTests(unittest.TestCase):
    def setUp(self):
        self.calls = [0,36,72,108]
        self.bank = ShutterBank(Counter((t,6,40) for t in (8,12,16,20,24)),
                                Counter({(12,6,41):1}),Counter({(16,6,42):1}))

    def test_costed_choices_and_reset(self):
        choices = list(alternatives(self.bank,self.calls,0))
        self.assertEqual(len(choices),25)
        best = min(choices,key=cost)
        self.assertEqual(best[2]['reach'],[1,1])
        self.assertLess(inventory(best)['blocks'],inventory(choices[0])['blocks'])
        for w,sites,info in choices[1:]:
            self.assertEqual(sorted(ts for *_,ts in info['muted']),[[16,88],[48,120]])
            self.assertEqual(len(info['bulbs']),2)
            self.assertTrue(all((x,y+1,z) not in w for x,y,z,_ in sites))
            self.assertEqual(sum(len(s[3]) for s in sites),self.bank.expand(self.calls).total())
        with self.assertRaises(ValueError):
            self.bank.emit(self.calls[:3],0)

    def test_long_reach_and_clearance(self):
        direct = self.bank.emit(self.calls,0)
        # Overhead supports block the direct raised bus but leave the farther one free.
        blocked = {(x,2,z) for x in range(20) for z in (-3,3)}
        farther = min(self.bank.layouts(self.calls,0,occupied=blocked),key=cost)
        self.assertEqual(farther[2]['reach'],[2,2])
        self.assertTrue(all('sticky_piston' in farther[0][p] for p in farther[2]['pistons']))
        x,y,z,_ = direct[1][0]
        self.assertFalse(list(self.bank.layouts(self.calls,0,occupied={(x,y+1,z)})))

    def test_unsafe_sweep_is_atomic(self):
        w = {}
        _note(w,(0,0,0),(6,39))
        w[0,1,1] = 'minecraft:stone'
        before = w.copy()
        with self.assertRaises(ValueError):
            shutter(w,(0,0,0),(0,0,1),2)
        self.assertEqual(w,before)
        self.assertFalse(optimize_tail(w,{}))
        self.assertEqual(w,before)

    def test_no_early_tap_or_safe_gap(self):
        self.assertFalse(list(self.bank.layouts([0,6],0)))
        dense = ShutterBank(Counter({(0,6,40):2}),Counter(),Counter({(0,6,41):1}))
        self.assertFalse(list(dense.layouts(self.calls,6)))

    def test_translation_and_downstream_common_voice(self):
        old = fixture(AlternatingBank)
        for cls in (ShutterBank,LongReach):
            score,w,m = fixture(cls)
            self.assertEqual(score,old[0])
            info = m['routes'][0]['bank']
            self.assertTrue(all('piston' in w[p] for p in info['pistons']))
            self.assertTrue(all('note_block' in w[x,y,z] for x,y,z,_ in info['muted']))
            self.assertEqual(sum(len(ts) for x,y,z,ts in info['muted']),4)
            self.assertIn([24,60,96,132],[s[3] for s in m['sites']])
            if cls is ShutterBank:
                self.assertLess(m['volume'],old[2]['volume'])
                self.assertLess(len(w),len(old[1]))
