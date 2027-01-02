import random
import unittest
from collections import Counter

from miaunoteblock.fractal.logic.compact_main import build_main
from miaunoteblock.fractal.logic.copper_song import _base, _nb
from miaunoteblock.fractal.logic.long_score import extract, search


class LongScoreTests(unittest.TestCase):
    def test_nested_ports_keep_short_and_sparse_programs_with_the_same_content(self):
        for start,half in ((7,4),(100000000,100003)):
            score = Counter({(start+j*half,1,41):2 for j in range(8)})
            score.update((start+2*j*half+1,2,41) for j in range(4))
            score[start+half+2,3,38] = 1
            chosen = search(score,start+8*half)
            self.assertEqual(chosen,(2*half,start))
            rest,parent,sub = extract(score,*chosen)
            self.assertEqual(parent,Counter({(1,2,41):1}))
            self.assertEqual(sub,Counter({(0,1,41):2}))
            self.assertEqual(rest,Counter({(start+half+2,3,38):1}))

    def test_nested_savings_against_exhaustive_port_allocation(self):
        rng = random.Random(17)
        for _ in range(15):
            score = Counter((rng.randrange(70),rng.randrange(2),40) for _ in range(85))
            score.update((4+j*6,0,40) for j in range(8))
            score.update((6+j*12,2,40) for j in range(4))
            candidates = []
            for period in range(8,70//4+1,2):
                for start in range(71-4*period):
                    _,parent,sub = extract(score,period,start)
                    if parent and sub and min(min(parent)[0],min(sub)[0])==0:
                        candidates.append((3*parent.total()+7*sub.total(),period,start))
            self.assertEqual(search(score,70),max(candidates)[1:])

    def test_four_pass_with_subphrase_and_release(self):
        score = Counter({(0, 2, 42): 1, (1202, 3, 49): 2})
        for t in (880, 960, 1040, 1120):
            score[t, 1, 36] = score[t+40, 1, 36] = 2
            score[t+17, 0, 43] = 1
        period, start = search(score, 1203)
        self.assertEqual((period, start), (80, 880))
        rest, parent, sub = extract(score, period, start)
        self.assertEqual((rest.total(), parent.total(), sub.total()), (3, 1, 2))
        for part, count in ((parent, 4), (sub, 8)):
            for j in range(count):
                for (t,i,k), n in part.items():
                    rest[start+t+j*320//count,i,k] += n
        self.assertEqual(rest, score)

    def test_tight_sand_assignment_and_clearance(self):
        rng = random.Random(0)
        notes = Counter((t,rng.randrange(6),40) for t in range(0,800,5)
                        for _ in range(rng.randrange(1,8)))
        sites = []
        w,_,stats = build_main(notes,30,12,layer_pitch=3,sites=sites)
        for mode in ('sand_swaps','sand_moves','tight','raised'):
            self.assertGreater(stats[mode],0)
        self.assertEqual(stats['tight']+stats['raised'],stats['risers'])
        actual = Counter()
        for x,y,z,(tick,) in sites:
            self.assertNotIn((x,y+1,z),w)
            actual[tick,w[x,y,z],w[x,y-1,z]] += 1
            if w[x,y-1,z]=='minecraft:sand':
                self.assertIn((x,y-2,z),w)
        self.assertEqual(actual,Counter((t,_nb((i,k)),_base((i,k))) for t,i,k in notes.elements()))
