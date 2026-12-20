import unittest
from collections import Counter, defaultdict
from miaunoteblock.fractal.logic.phrases import diagonals,phrase

class PhraseTests(unittest.TestCase):
    def test_long_lag(self):
        c={1:Counter({(0,40):3}),802:Counter({(0,40):2,(1,40):4})}
        self.assertEqual(dict(diagonals(c,803)),{801:Counter({1:2})})

    def test_single_attack_or_consumed_beat_splits(self):
        for tick,n in ((4,1),(64,1),(4,0)):
            c=defaultdict(Counter)
            for t in (1,2,3,5,6,7): c[t][0,40]=c[t+60][0,40]=1
            c[tick][1,42]=n
            self.assertEqual(phrase(c,0,10,60),[])

    def test_matched_rests(self):
        c=defaultdict(Counter)
        for t in (1,3,6,10): c[t][0,40]=c[t+60][0,40]=1
        self.assertEqual([t for t,_ in phrase(c,0,12,60)],[1,3,6,10])

    def test_no_bridge(self):
        c=defaultdict(Counter)
        for t in (1,2,3,7,8,9,10): c[t][0,40]=c[t+60][0,40]=1
        for t in (4,5): c[t][1,38]=1
        self.assertEqual([t for t,_ in phrase(c,0,20,60)],[7,8,9,10])
