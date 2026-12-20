from collections import Counter, defaultdict
import unittest
from miaunoteblock.fractal.logic.inline_lr import regions, delayed, feeder

class Regions(unittest.TestCase):
    def test_late_duplicates(self):
        cols=defaultdict(Counter)
        for t in (600,604,608):
            cols[t][0,40]=cols[t+128][0,40]=2
        # Three attacks, even doubled, are still below the phrase minimum.
        self.assertIsNone(delayed(cols,800))
        cols[612][0,40]=cols[740][0,40]=2
        self.assertIn((8,599,128),list(regions(cols,800)))
        _,first,trial=delayed(cols,800)
        self.assertEqual((first,trial[5]),(599,128))
        for t in (600,604,608): cols[t][0,40]=0
        self.assertIsNone(delayed(cols,800))

    def test_route(self):
        for tick in (60,186,807,840):
            w={};feeder(w,tick)
            self.assertEqual(tick-(10 if tick<=410 else 12),sum(int(s.split('delay=')[1][0]) for s in w.values() if 'repeater' in s))
