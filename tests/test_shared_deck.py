"""Physical fork tests. Synthetic attacks exercise wiring, not phrase selection."""
from collections import Counter
import unittest

from miaunoteblock.fractal.logic.compact_main import build_main, _deck_plan


class SharedDeckTest(unittest.TestCase):
    def test_shared_attacks_and_isolated_outer_feeds(self):
        for count in (2,3,4,5):
            with self.subTest(count=count):
                tracks = [[(72,[(0,42)]*2),(82,[(0,44)])] for _ in range(count)]
                tracks[0][:0] = [(8,[(0,39)]*2),(20,[(0,41)]),(36,[(0,42)])]
                sites = []
                w,lead,m = build_main({},20,4,tracks=tracks,shared_deck=True,
                                       tight_fan=True,layer_pitch=3,sites=sites)
                self.assertEqual(count,m['shared_rows'])
                self.assertEqual(4,m['pickup_boxes'])
                x,y,z = m['deck_tap']
                self.assertIn('repeater[',w[x-1,y,z])
                self.assertEqual(Counter(ts[0] for *_,ts in sites),
                                 Counter({8:2,20:1,36:1,72:2*count,82:count}))
                for a,b,c,(tick,) in sites:
                    self.assertNotIn((a,b+1,c),w)
                    self.assertEqual(tick+lead>m['shared_rt'],b>=y)
                self.assertLess(m['shared_rt']+1+3*((count-1)//2),72+lead)

    def test_short_approach_falls_back(self):
        rows = [[(1,[(0,36)]*2),(200,[(0,36)])] for _ in range(2)]
        self.assertIsNone(_deck_plan(rows,4,20,2))
        self.assertIsNone(_deck_plan(rows[:1],4,20,2))
        w,_,m = build_main({},20,4,tracks=rows,shared_deck=True,tight_fan=True)
        self.assertNotIn('shared_rows',m)
        self.assertEqual(w,build_main({},20,4,tracks=rows,tight_fan=True)[0])

    def test_no_partial_chord_at_capacity_boundary(self):
        rows = [[(20,[(0,36)]),(999,[(0,40)]),(1200,[(0,42)])] for _ in range(3)]
        line,_ = _deck_plan(rows,4,20,2)
        self.assertEqual([(20,[(0,36)]*3)],[(t,c) for t,c in line if isinstance(c,list)])
        self.assertIsInstance(line[-1][1],int)
        self.assertLess(line[-1][0],999)
