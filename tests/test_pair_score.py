import unittest
from collections import Counter
from miaunoteblock.fractal.logic.pair_score import select_pair


class PairTests(unittest.TestCase):
    def test_full_pair(self):
        score = Counter((t+128*j,0,k) for j in range(2) for t in range(4,125,12)
                        for k in ([40+j] if t in (4,52,88,124) else [42,42,47]))
        w,m = select_pair(score,270)
        self.assertEqual([f['position'] for f in m['forks']], ['front','middle','middle','rear'])
        self.assertEqual(len(m['sites']),29)
        self.assertEqual(Counter(t for *_,ts in m['sites'] for t in ts),Counter(t for t,i,k in score.elements()))
        self.assertTrue(all((x,y+1,z) not in w for x,y,z,_ in m['sites']))

    def test_exact(self):
        _,m = select_pair(Counter((t,1,40) for t in [0,12,64,76]),100)
        self.assertEqual((m['period'],len(m['sites']),m['bulbs']), (64,2,[]))

    def test_irregular_and_close(self):
        for ticks in ([0,12,64,78],[0,2,64,66]):
            with self.assertRaises(ValueError):
                select_pair(Counter((t,0,40+int(t==ticks[-1])) for t in ticks),100)
