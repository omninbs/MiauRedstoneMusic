from collections import Counter
from random import Random
from unittest import TestCase

from miaunoteblock.fractal.logic.content_lr import ContentIndex, align_phrases, allocate, classify
from miaunoteblock.fractal.logic.multi_lr import compile_multi, generic_plan, improve_content, place
from miaunoteblock.fractal.logic.branch_bank import BranchBank, coalesce
from miaunoteblock.fractal.logic.alternating_bank import split_alternating
from miaunoteblock.fractal.logic.lr_clock import trunk


def expand(modules):
    result = Counter()
    for body,starts in modules:
        for u in starts:
            result.update({(t+u,i,k):n for (t,i,k),n in body.items()})
    return result


class ContentTests(TestCase):
    def test_independent_irregular_pattern_from_edited_chords(self):
        from paper_lr_content import fixture
        score = fixture()
        # Each complete chord containing pitch 45 is unique.
        # Both copies must follow the edited attacks, independently of 40.
        for w,m in (improve_content(score,None,[],(),[])[1:],compile_multi(score,[])):
            self.assertEqual(m['content']['proposal'],'content')
            self.assertEqual(m['content']['partial_chord_boxes'],2)
            self.assertEqual(len(m['sites']),10)
            self.assertEqual(sum(p[3]==[7,33,72,118] for p in m['sites']),2)
            self.assertIn([0,26,65,111],[r['starts'] for r in m['routes']])
            self.assertEqual(sum(len(p[3]) for p in m['sites']),score.total())
        boxes,blocks,repeaters = m['previous_cost']
        self.assertLess(len(m['sites']),boxes)
        self.assertLess(len(w),blocks)
        self.assertLess(sum('repeater[' in s for s in w.values()),repeaters)

    def test_independent_proposal_separates_retrigger_conflicts(self):
        from miaunoteblock.fractal.logic.content_lr import content_plans, content_ports
        score = Counter((t,0,40) for t in (0,1,2,30,31,32,100,103,104))
        ports = Counter()
        content_ports(score,ports)
        self.assertTrue(ports)
        self.assertTrue(all(b-a>=9 for s in ports for a,b in zip(s,s[1:])))
        for parts in content_plans(ContentIndex(score),score,ports):
            self.assertEqual(expand(parts),score)

    def test_exhaustive_substrings_with_overlaps(self):
        rng = Random(441)
        for size in range(1,32):
            index = ContentIndex(Counter((j*j,0,40+rng.randrange(3)) for j in range(size)))
            seq = index.tokens
            for a in range(size):
                for b in range(a+1,size+1):
                    word = seq[a:b]
                    self.assertEqual(index.locate(word),
                                     [p for p in range(size) if seq[p:p+len(word)]==word])
            for repeat in index.repeats():
                starts = sorted(index.order[repeat.lo:repeat.hi])
                first = starts[0]
                self.assertEqual(index.locate(seq[first:first+repeat.depth]),starts)

    def test_sparse_unbounded_phrase_and_arbitrary_intro(self):
        score = Counter({(1,1,36):1})
        for j in range(277):
            for offset in (133,12000000,30000100):
                score[offset+j*j*61,0,40+j%15] += 1+j%4
        idx = ContentIndex(score)
        self.assertEqual(idx.locate(idx.tokens[1:278]),[1,278,555])
        parts = generic_plan(score,max_length=2)
        self.assertEqual(expand(parts),score)
        self.assertTrue(any(len(body)==277 and len(s)==3 for body,s in parts))

    def test_same_content_different_clocks(self):
        score = Counter((t,0,k) for t,k in [(5,40),(11,44),(29,40),(600,44)])
        idx = ContentIndex(score)
        self.assertEqual(idx.locate(idx.tokens[:2]),[0,2])
        rep = next(r for r in idx.repeats() if r.depth==2)
        self.assertFalse(list(idx.physical_groups(rep)))
        self.assertEqual(expand(generic_plan(score)),score)

    def test_weighted_insertions_partial_chords_and_moving_offset(self):
        a = Counter({(1,0,40):3,(1,1,40):2,(6,1,46):1,(7,0,44):1})
        b = Counter({(2,2,39):1,(100,0,40):2,(100,1,40):2,(105,1,48):2,(401,0,44):1})
        rails,l,r = align_phrases(a,b)
        self.assertEqual(set(rails),{99,394})
        self.assertEqual(l,Counter({(1,0,40):1,(6,1,46):1}))
        self.assertEqual(r,Counter({(2,2,39):1,(105,1,48):2}))
        self.assertEqual(l+sum(rails.values(),Counter()),a)
        self.assertEqual(r+expand([(voice,[d]) for d,voice in rails.items()]),b)
        self.assertFalse(align_phrases(a,a)[1])
        self.assertFalse(align_phrases(a,Counter())[0])

    def test_rhythm_change_preserves_playable_prefix(self):
        score = Counter((t,0,k) for t,k in [(0,40),(1,42),(2,44),(23,40),(24,42),(99,44)])
        index = ContentIndex(score)
        self.assertEqual(index.locate(index.tokens[:3]),[0,3])
        parts = generic_plan(score)
        self.assertEqual(expand(parts),score)
        self.assertTrue(any(b.total()==2 and s==[0,23] for b,s in parts))

    def test_disjoint_partial_chords_reuse_without_intervals(self):
        score = Counter({(t,0,42):3 for t in (0,12,24,36,48)})
        score[12,1,42] += 1
        score[10000,1,50] += 1
        score[10012,1,50] += 1
        group = allocate(ContentIndex(score),score,[[0,12],[0,24]],[1,1])
        self.assertEqual(expand(group),score)
        self.assertGreater(classify(score,group)['partial_chord_boxes'],0)
        self.assertIn((10000,1,50),group[0][0])

    def test_mixed_clock_branches_and_empty_side(self):
        calls = list(range(0,512,64))
        modules = [(Counter({(1000*j,0,40+j):1}),s)
                   for j,s in enumerate((calls,calls[:4],calls[:4:2]))]
        [(bank,root)] = coalesce(modules)
        self.assertEqual(bank.selectors,('prefix','alternate'))
        self.assertEqual(bank.expand(root),expand(modules))
        w,m = place(expand(modules),[(bank,root)],52,0)
        self.assertEqual(m['copper_routes'],[0])
        ctrl = m['routes'][0]['bank']
        self.assertEqual(len(ctrl['gates']),2)
        self.assertTrue(all('mode=subtract' in w[g] for g in ctrl['gates']))
        for bits in range(2,6):
            for period in (43,44,64,128,150):
                self.assertEqual(trunk({},0,pulse_train=(bits,period))['clock_count'],1<<bits)
        with self.assertRaises(ValueError):
            BranchBank((Counter(),Counter()),('prefix',)).split([0,30,60])

    def test_alternating_late_pickup_and_feeder_delay(self):
        calls = [0,22,56,92]
        score = Counter((t,0,40) for t in calls)
        score.update((t+250,1,41) for t in calls[::2])
        bank,rest = split_alternating(score,calls)
        self.assertFalse(rest)
        self.assertEqual(bank.expand(calls),score)
        w0,p0,_ = bank.emit(calls,5)
        w1,p1,_ = bank.emit(calls,17)
        self.assertGreater(len(w1),len(w0))
        self.assertEqual([p[0]+4 for p in p0],[p[0] for p in p1])
