"""Small exact oracles for joint assignment, compact supports and clock taps."""
import sys
from collections import Counter
from importlib.util import find_spec
from itertools import combinations
from unittest import TestCase, skipUnless
from unittest.mock import patch

from miaunoteblock.fractal.logic.compact_main import build_main
from miaunoteblock.fractal.logic.joint_lr import expand, joint_allocation
from miaunoteblock.fractal.logic.long_score import sparse_counter, _rotate_ramp
from miaunoteblock.fractal.logic.repack import pair_exchanges


@skipUnless(find_spec('highspy'), 'optional joint solver')
class JointTests(TestCase):
    def test_full_chords_and_edited_links_break_ties_without_spending_a_box(self):
        from miaunoteblock.fractal.logic.frequent import roll
        for count,expected in ((3,{10}),(4,{0,20})):
            # Prefer the middle edge unless it would prevent a second pair.
            parts = [(Counter({(0,1,45):1}),[0,10]),
                     (Counter({(10*t,1,45):1 for t in range(2,count)})+
                      Counter({(40,2,44):1}),[0])]
            score = expand(parts)
            chords = roll(score+Counter({(20,3,46):1}))
            evidence = Counter({(10,20,1,45):1})
            group = joint_allocation(score,parts,ends=[20,40],pack=True,
                                     content=(chords,evidence))
            self.assertEqual(expand(group),score)
            self.assertEqual(group[0][0],Counter((t,1,45) for t in expected))

    def test_two_occupied_pairs_must_move_together(self):
        # A length-five augmenting path. Neither occupied pair can be
        # replaced on its own. An isolated tone keeps the singles fan alive.
        parts = [(Counter({(12,1,45):1,(36,1,45):1,(60,1,46):1}),[0,12]),
                 (Counter({(0,1,45):1,(60,1,45):1,(79,4,50):1}),[0])]
        score = expand(parts)
        self.assertEqual(pair_exchanges(parts),parts)
        group = joint_allocation(score,parts)
        self.assertEqual(expand(group),score)
        self.assertEqual(sum(b.total() for b,s in group),5)
        self.assertEqual(group[1][0],Counter({(79,4,50):1}))
        self.assertEqual(expand(parts),score)
        bounded = joint_allocation(score,parts,origins=[12,0])
        self.assertEqual(sum(b.total() for b,s in bounded),6)

    def test_irregular_calls_keep_duplicate_tones_and_other_instruments(self):
        parts = [(Counter({(9,1,45):1}),[0,15,54]),
                 (Counter({(t,1,45):2 for t in (0,15,54)})+Counter({(55,2,45):1}),[0])]
        score = expand(parts)
        result = joint_allocation(score,parts,limits=[1,3],pack=True)
        self.assertEqual(expand(result),score)
        self.assertEqual(result[0][0][0,1,45],1)
        self.assertEqual(result[1][0][15,1,45],1)
        self.assertEqual(result[1][0][55,2,45],1)
        self.assertIsNone(joint_allocation(score,parts,limits=[1,1],origins=[9,0]))

    def test_all_small_assignments_against_exhaustive_search(self):
        # Preserve one anchor per port so each program stays nonempty.
        for take in range(2,7):
            for ticks in combinations(range(6),take):
                parts = [(Counter({(70,1,44):1}),[0,10]),
                         (Counter({(70,1,45):1}),[0,20]),
                         (Counter((10*t,1,46) for t in ticks)+Counter({(90,1,47):1}),[0])]
                score = expand(parts)
                group = joint_allocation(score,parts)
                self.assertEqual(expand(group),score)
                edges = [(a,b) for a,b in combinations(ticks,2) if b-a in (1,2)]
                matched = max(k for k in range(1+take//2) for subset in combinations(edges,k)
                              if len({t for pair in subset for t in pair})==2*k)
                self.assertEqual(sum(b.total() for b,s in group),3+take-matched)

    def test_bad_calls_and_bounds(self):
        body = Counter({(0,1,44):1})
        with self.assertRaises(ValueError):
            joint_allocation(body,[(body,[0,15,15])])
        with self.assertRaises(ValueError):
            joint_allocation(body,[(body,[0])],limits=[])


class PhysicalTests(TestCase):
    def test_wire_rotation_is_invertible_and_has_four_distinct_sides(self):
        state = 'minecraft:redstone_wire[east=up,west=side,north=none,south=none,power=0]'
        for turn,up in [(1,'south'),(-1,'north')]:
            rotated = _rotate_ramp(state,turn)
            self.assertIn(up+'=up',rotated)
            for key in ('east','west','north','south'):
                self.assertEqual(rotated.count(key+'='),1)
            self.assertEqual(_rotate_ramp(rotated,-turn),state)

    def test_no_solver_keeps_existing_path(self):
        with patch.dict(sys.modules,{'highspy':None}):
            body = Counter({(0,1,44):1})
            self.assertIsNone(joint_allocation(body,[(body,[0])]))

    def test_spare_slot_keeps_sand_supported(self):
        times = [1,11,16,34,44,49,60,61,67,74,77,80,83,92,93,96,111,112,115,
                 116,120,142,144,146,148]
        body = Counter((t,3 if t==times[-1] else 1,40) for t in times)
        tracks = [[(t,[(i,k)]) for t,i,k in body]]
        sites = []
        old = build_main(body,18,layer_pitch=3,tight_fan=True,tracks=tracks)[2]
        w,_,new = build_main(body,18,layer_pitch=3,tight_fan=True,tracks=tracks,
                             spare_slots=True,sites=sites)
        self.assertLess(new['raised'],old['raised'])
        self.assertEqual([p[3][0] for p in sites],times)
        x,y,z,_ = sites[-1]
        self.assertEqual(w[x,y-1,z],'minecraft:sand')
        self.assertIn('smooth_stone',w[x,y-2,z])
        self.assertTrue(all((x,y+1,z) not in w for x,y,z,_ in sites))
        self.assertEqual(sum('note_block[' in s for s in w.values()),len(times))

    def test_independent_pickup_and_clocked_tail(self):
        body = Counter({(70,1,44):1,(1281,1,48):3,(1293,5,45):5})
        w,sites,lamps,banks = {},[],[],[]
        sparse_counter(w,body,100,18,22,64,21,sites,lamps,banks)
        self.assertEqual(Counter(p[3][0] for p in sites),Counter({170:1,1381:3,1393:5}))
        self.assertEqual([b['stats']['notes'] for b in banks],[1,8])
        self.assertEqual(banks[1]['clock']['delay'],1295)
        self.assertEqual(len(lamps),4)
        self.assertIn('repeater',w[tuple(banks[1]['clock_probe'])])
        self.assertLess(sum('repeater[' in s for s in w.values()),1281//4)
        for bad in [Counter({(70,1,44):2}),Counter({(3,1,44):1,(30,1,44):1})]:
            with self.assertRaises(ValueError):
                sparse_counter({},bad,100,18,22,64,21,[],[],[])
