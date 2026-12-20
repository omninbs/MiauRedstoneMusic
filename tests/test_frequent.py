import unittest
from collections import Counter
from random import Random

from miaunoteblock.fractal.logic.frequent import correlations, itemsets, local, plan, roll
from miaunoteblock.fractal.logic.long_score import extract


class FrequentTests(unittest.TestCase):
    def test_correlation_matches_multiset_at_every_shift(self):
        rng = Random(17)
        score = Counter((rng.randrange(30), rng.randrange(3), rng.randrange(36,41))
                        for _ in range(190))
        for (dt,dk), count in correlations(score,30,range(-3,4)):
            self.assertEqual(count, sum(min(n,score[t+dt,i,k+dk])
                                        for (t,i,k),n in score.items()))

    def test_support_counts_columns_not_unisons(self):
        score = Counter({(t,0,40):3 for t in (1,5,21,25)})
        for t in (1,21): score[t,1,41] = 1
        sets = itemsets(roll(score),2)
        self.assertEqual(sets[0,(0,40),(1,41)],{1,21})
        self.assertEqual(sets[4,(0,40),(0,40)],{1,21})
        self.assertFalse(itemsets(roll(score),3))

    def test_unmatched_column_splits_short_runs(self):
        score = Counter((t+u,0,40) for u in (0,40) for t in (0,2,4,8,10,12,14))
        score[46,1,39] = 1
        bank = local(score,set(roll(score)),0,40,20)
        self.assertEqual(bank.runs,[[8,14,4]])
        self.assertEqual(bank.notes.total(),4)
        self.assertLessEqual(bank.expanded(),score)

    def test_no_double_spending_when_windows_overlap(self):
        score = Counter({(t+u,0,42):n for u,n in [(0,1),(20,2),(40,1),(60,1)]
                         for t in (0,2,4,6)})
        bank = local(score,set(roll(score)),0,20,60)
        self.assertEqual(bank.notes.total(),8)
        self.assertLessEqual(bank.expanded(),score)
        self.assertEqual((score-bank.expanded()).total(),4)

    def test_stagger_restores_excess_at_original_ticks(self):
        from miaunoteblock.fractal.logic.frequent import stagger
        score = Counter({(t+u,0,40): 10 for t in (0,5,10,15) for u in (1000,1160)})
        score[1400,1,44] = 12
        mined = (320,1250,score,Counter(),Counter(),None,None,{})
        result = stagger(score,mined)
        main,bank,extra = result[2],result[7],result[8]
        self.assertEqual((bank.start,bank.gap),(1000,160))
        self.assertEqual(extra,Counter({(400,1,44):3}))
        restored = main + bank.expanded()
        for (t,i,k),n in extra.items(): restored[t+bank.start,i,k] += n
        self.assertEqual(restored,score)
        with self.assertRaisesRegex(ValueError,'no excess voices'):
            stagger(score,mined,capacity=12)

    def test_joint_plan_reconstructs_multiple_regions(self):
        score = Counter((t+u,0,36+t//4) for u in (0,200) for t in range(0,52,4))
        for u in (1300,1460,1620,1780):
            for t in range(0,60,5):
                for offset in (0,80): score[u+t+offset,1,35+t//5] += 1
                score[u+t,2,45] += 2
                if u<1600: score[u+t,4,48] += 1
        g,a,rest,parent,sub,opening,late,_ = plan(score,1940)
        self.assertEqual((a,g,opening.gap),(1300,160,200))
        self.assertTrue(late.notes and opening.notes)
        self.assertEqual(rest+opening.expanded()+late.expanded(),extract(score,g,a)[0])
        restored = rest+opening.expanded()+late.expanded()
        for body,n in ((parent,4),(sub,8)):
            for j in range(n):
                for (t,i,k),count in body.items(): restored[a+j*4*g//n+t,i,k] += count
        self.assertEqual(restored,score)
