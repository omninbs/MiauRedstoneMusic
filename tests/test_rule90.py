import unittest
from collections import Counter
from miaunoteblock.fractal.logic.rule90 import state, period, edges, intervals, simulate
from miaunoteblock.fractal.logic.native_lr import split, ring


class Clock(unittest.TestCase):
    def test_formula(self):
        rows = simulate(64,256)
        self.assertEqual([''.join(map(str,r[:4])) for r in rows[:9]],
                         '0000 1111 0111 1011 0001 1110 0110 1010 0000'.split())
        for i in range(1,65):
            self.assertEqual([r[i-1] for r in rows],[state(i,t) for t in range(257)])
            self.assertEqual(sum(intervals(i)),period(i))
            self.assertEqual(edges(i),[t for t in range(1,period(i)+1) if rows[t][i-1]>rows[t-1][i-1]])

    def test_shifted(self):
        notes = [(0,0,40),(999,0,41)] + [(201+32*j,1,k) for j in range(4) for k in (37,37,40+j%2)]
        banks = split(notes,32,200)
        slots = dict(A=[0,2],B=[1,3],Loop=range(4),Main=[0])
        self.assertEqual(Counter(notes),Counter((t+(200 if name!='Main' else 0)+32*j,i,k)
            for name,bank in banks.items() for t,i,k in bank.elements() for j in slots[name]))
        self.assertIn((-3,1,1),ring(32))
        self.assertNotIn((-3,1,1),ring(32,'ripple'))
