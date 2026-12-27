import unittest
from collections import Counter
from unittest.mock import patch

from miaunoteblock.fractal.logic.generic_lr import (
    ModuleCandidate,
    candidate_events,
    columns_from_events,
    expand_candidate,
    find_candidates,
    greedy_module_plan,
    select_candidates,
    window_signature,
)
from miaunoteblock.fractal.logic.multi_lr import generic_plan


class GenericLRTests(unittest.TestCase):
    def test_exact_chord_repeats_as_whole_columns(self):
        events=[]
        chord=[(0,40),(0,44),(0,47),(1,36)]
        for base in (0,8,16):
            events.extend((base+t,inst,key) for t, (inst,key) in enumerate(chord))
        cols=columns_from_events(events)
        cs=find_candidates(cols,min_length=4,max_length=4,kinds=('exact',))
        self.assertTrue(cs)
        self.assertGreaterEqual(cs[0].repetitions,3)
        self.assertEqual(cs[0].covered_events,12)

    def test_transposed_interval_repeats(self):
        events=[]
        for base,shift in ((0,0),(8,5),(16,0)):
            events += [(base,0,40+shift),(base,0,44+shift),(base+2,1,36+shift)]
        cols=columns_from_events(events)
        cs=find_candidates(cols,min_length=3,max_length=3,kinds=('interval',))
        self.assertTrue(cs)
        self.assertEqual(cs[0].signature_kind,'interval')
        self.assertEqual(len(cs[0].calls),3)
        self.assertEqual(cs[0].transposes[1],5)

    def test_rhythm_ignores_pitch_but_keeps_instrument_multiplicity(self):
        events=[]
        for base,keys in ((0,(40,44)),(6,(47,47)),(12,(42,49))):
            events += [(base,0,keys[0]),(base,0,keys[1]),(base+2,1,36)]
        cols=columns_from_events(events)
        cs=find_candidates(cols,min_length=3,max_length=3,kinds=('rhythm',))
        self.assertTrue(cs)
        self.assertEqual(cs[0].signature_kind,'rhythm')
        self.assertEqual(window_signature(cols,0,3,'rhythm')[0],((0,2),))

    def test_arbitrary_starts_and_nonoverlap_selection(self):
        events=[(t,0,40) for t in (2,5,8,11,14,20,23,26,29)]
        cols=columns_from_events(events)
        cs=find_candidates(cols,min_length=3,max_length=3,kinds=('exact',))
        self.assertTrue(cs)
        chosen=select_candidates(cs)
        self.assertTrue(chosen)
        self.assertTrue(all(len(c.calls)>=2 for c in chosen))

    def test_duplicate_multiplicity_survives(self):
        cols=columns_from_events([(0,0,40),(0,0,40),(1,1,36)])
        self.assertEqual(cols[0].counter()[(0,40)],2)
        self.assertEqual(window_signature(cols,0,2,'exact')[0],((0,40,2),))

    def test_nonzero_start_exact_expands_to_original_counter(self):
        source=Counter()
        for base in (5,12):
            source[base,0,40] += 2
            source[base+1,1,36] += 1
            source[base+2,0,44] += 3
        cols=columns_from_events(source,start=0)
        candidates=find_candidates(cols,min_length=3,max_length=3,kinds=('exact',))
        candidate=next(c for c in candidates if c.calls==(5,12))
        expanded=expand_candidate(cols,candidate)
        self.assertEqual(expanded,source)
        self.assertEqual(candidate_events(cols,candidate).total(),6)
        self.assertEqual(expanded.total(),12)

    def test_nonzero_start_interval_transposes_match_expansion(self):
        source=Counter()
        for base,shift in ((4,0),(11,5),(18,-2)):
            source[base,0,40+shift] += 2
            source[base+2,1,36+shift] += 1
        cols=columns_from_events(source,start=0)
        candidates=find_candidates(cols,min_length=3,max_length=3,kinds=('interval',))
        candidate=next(c for c in candidates if c.calls==(4,11,18))
        self.assertEqual(candidate.transposes,(0,5,-2))
        self.assertEqual(expand_candidate(cols,candidate),source)

    def test_rhythm_candidate_is_analysis_only(self):
        events=[]
        for base,shift in ((2,0),(8,7)):
            events += [(base,0,40+shift),(base+1,1,36+shift)]
        cols=columns_from_events(events,start=0)
        candidate=find_candidates(cols,min_length=2,max_length=2,kinds=('rhythm',))[0]
        with self.assertRaisesRegex(ValueError,'analysis-only'):
            expand_candidate(cols,candidate)

    def test_small_search_covers_length_five_and_seven(self):
        for length in (5,7):
            events=[]
            for base in (3,3+length+2):
                events.extend((base+rel,rel%2,40+rel) for rel in range(length))
            cols=columns_from_events(events,start=0)
            candidates=find_candidates(cols,min_length=2,max_length=length,kinds=('exact',))
            self.assertTrue(any(c.length==length and c.calls==(3,3+length+2) for c in candidates), length)

    def test_greedy_plan_conserves_full_counter_with_nonzero_first_call(self):
        source=Counter({(2,3,70):1})
        for base in (9,15,21):
            source[base,0,40] += 2
            source[base+1,1,36] += 3
        plans=greedy_module_plan(source,min_length=2,max_length=2,max_modules=4)
        self.assertTrue(plans)
        body,starts,candidate=plans[0]
        self.assertGreater(candidate.calls[0],0)
        expanded=expand_candidate(columns_from_events(source),candidate)
        absolute=Counter({(min(source)[0]+t,i,k):n for (t,i,k),n in expanded.items()})
        expected=Counter({key:value for key,value in source.items() if key[0] != 2})
        self.assertEqual(absolute,expected)
        rebuilt=Counter()
        base_tick=min(source)[0] + candidate.calls[0]
        for start in starts:
            for (rel,inst,key),count in body.items():
                rebuilt[base_tick + start + rel,inst,key] += count
        self.assertEqual(rebuilt,expected)

    def test_multi_generic_plan_rejects_overlapping_whole_column_windows(self):
        score=Counter({(2,9,70):1,(5,0,40):4,(15,0,40):4,(8,1,50):4,(18,1,50):4})
        first=ModuleCandidate(3,5,'exact',(),(3,13),(),8,4,1.0)
        second=ModuleCandidate(6,5,'exact',(),(6,16),(),8,4,0.9)
        with patch('miaunoteblock.fractal.logic.generic_lr.find_candidates',return_value=(first,second)):
            modules=generic_plan(score,max_length=5,max_modules=8)
        shared=[module for module in modules if len(module[1])>1]
        self.assertEqual(len(shared),1)
        rebuilt=Counter()
        for body,starts in modules:
            for start in starts:
                rebuilt.update({(t+start,i,k):n for (t,i,k),n in body.items()})
        self.assertEqual(rebuilt,score)


if __name__=='__main__':
    unittest.main()
