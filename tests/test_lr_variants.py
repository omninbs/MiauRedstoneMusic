import unittest
from collections import Counter
from miaunoteblock.fractal.logic.frequent import Bank
from miaunoteblock.fractal.logic.lr_variants import extend, attach


class VariantTests(unittest.TestCase):
    def test_reserve_two_passes_without_chaining(self):
        base = Bank(100, 40, Counter({(0,0,44):1}), [])
        pool = Counter({(105,1,42):3, (145,1,42):2, (110,1,42):1, (150,1,42):1})
        original = base.expanded()+pool
        result = extend(base, pool, 5, 2)
        self.assertEqual(result.expanded()+pool, original)
        self.assertEqual(result.notes.total(), 3)
        self.assertEqual(base.notes.total(), 1)

    def test_alternating_fork_and_reset(self):
        first = Bank(0, 480, Counter({(435,7,51):1}), [])
        m = dict(sites=[[0,0,0,[435,915]]], bulbs=[], banks=[], ear=(0,0,0), sound_lead_gt=59)
        w = {(1,0,0):'minecraft:repeater[facing=east]'}
        attach(w,m,first,[(450,(7,47),(7,40)),(470,(7,42),(7,40))])
        self.assertEqual([p[3] for p in m['sites'][1:]], [[450],[930],[470],[950]])
        self.assertEqual(m['bulbs'][0][3], [[946,True],[1906,False]])
        self.assertEqual(len(m['bulbs']),2)
