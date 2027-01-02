from collections import Counter
from random import Random
from unittest import TestCase

from miaunoteblock.fractal.logic.content_lr import ContentIndex, allocate
from miaunoteblock.fractal.logic.dense_score import split_demand
from miaunoteblock.fractal.logic.long_score import delayed_lane
from miaunoteblock.fractal.logic.multi_lr import _route, place
from miaunoteblock.fractal.logic.repack import pair_exchanges, promote, separated


def expand(parts):
    events = Counter()
    for body,starts in parts:
        for u in starts:
            events.update({(t+u,i,k):n for (t,i,k),n in body.items()})
    return events


class RepackTests(TestCase):
    def test_replace_one_pair_by_two_on_different_inputs(self):
        parts = [(Counter({(20,0,44):1}),[0,12]),
                 (Counter({(50,0,46):1}),[0,16]),
                 (Counter({(4,0,44):1,(48,0,44):1}),[0])]
        score = expand(parts)
        chosen = pair_exchanges(parts)
        self.assertEqual(expand(chosen),score)
        self.assertEqual(sum(b.total() for b,_ in chosen),3)
        self.assertEqual(expand(parts),score)
        self.assertEqual(pair_exchanges(parts,origins=[0,10]),parts)

    def test_one_copy_cannot_fill_both_ends(self):
        parts = [(Counter({(10,0,44):1}),[0,24]),
                 (Counter({(50,0,46):1}),[0,12]),
                 (Counter({(22,0,44):1}),[0])]
        self.assertEqual(pair_exchanges(parts),parts)

    def test_promote_shorter_replay_without_double_counting(self):
        parts = [(Counter({(35,0,41):1}),[0,12,24,36]),
                 (Counter({(10,0,42):1}),[0,12]),
                 (Counter({(34,0,42):1,(46,0,42):1}),[0])]
        result = promote(parts)
        self.assertEqual(expand(result),expand(parts))
        self.assertEqual(result[0][0][10,0,42],1)
        self.assertEqual(len(result),1)

    def test_randomized_multiset_and_capacity(self):
        rng = Random(54)
        for _ in range(35):
            score = Counter((rng.randrange(20)*12,rng.randrange(2),rng.randrange(40,43))
                            for _ in range(150))
            modules = allocate(ContentIndex(score),score,[[0,12,24,36],[0,24],[0,12]],[1,1,1])
            for reverse in (True,False):
                group = pair_exchanges(promote(modules),reverse)
                self.assertEqual(expand(group),score)
                self.assertLessEqual(sum(b.total() for b,_ in group),sum(b.total() for b,_ in modules))
                for b,s in group:
                    if len(s)>1:
                        self.assertLessEqual(max(Counter(t for t,i,k in b.elements()).values()),3)

    def test_profile_separation_and_clock_compensation(self):
        a = {(0,-1,0):1,(0,0,8):1,(0,3,1):1}
        b = {(0,-1,0):1,(0,0,0):1,(0,3,-6):1}
        self.assertFalse(separated([a,b],[(0,0,0),(0,0,8)]))
        self.assertTrue(separated([a,b],[(0,0,0),(0,0,10)]))
        self.assertFalse(separated([a,b],[(0,0,0),(0,4,0)]))
        parts = [(Counter({(t,0,k):1}),[0,12]) for t,k in [(0,40),(3,41),(12,44)]]
        score = expand(parts)
        layouts = _route(score,parts,40,0,preview_only=True)
        self.assertTrue(layouts)
        for layout in layouts:
            w,m = place(score,parts,40,0,layout=layout)
            for r in m['routes']:
                self.assertEqual(2*(r['arrival_rt']+r['delay_rt']+1),m['lead_gt'])
                self.assertIn('repeater',w[r['entry']])

    def test_late_demand_is_triggered_by_a_real_counter(self):
        score = Counter({(1,0,40):6,(3012,0,44):9,(3020,0,41):2})
        early,tail,tick = split_demand(score,3)
        self.assertEqual(tick,3012)
        self.assertEqual(early+tail,score)
        self.assertEqual(tail.total(),5)
        w,sites,bulbs,banks = {},[],[],[]
        delayed_lane(w,tail,tick,26,64,21,sites,bulbs,banks)
        self.assertEqual(Counter(p[3][0] for p in sites),Counter({3012:3,3020:2}))
        self.assertEqual(banks[0]['clock']['delay'],3011)
        self.assertEqual(len(bulbs),5)
        self.assertLess(sum('repeater[' in s for s in w.values()),3012//4)
        with self.assertRaises(ValueError):
            split_demand(early,3)
