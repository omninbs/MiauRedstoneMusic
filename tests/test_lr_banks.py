from collections import Counter
from math import dist
from unittest import TestCase

from miaunoteblock.fractal.logic.alternating_bank import split_alternating
from miaunoteblock.fractal.logic.finite_bank import split_finite
from miaunoteblock.fractal.logic.multi_lr import compile_multi, place
from miaunoteblock.fractal.logic.physical import STONE
from miaunoteblock.fractal.logic.placement import ear_radius, listening_position


class PhysicalBankTests(TestCase):
    def test_every_entry_has_a_real_feed_and_compensated_arrival(self):
        modules = [(Counter({(j*7,0,40+j):1}), [0]) for j in range(4)]
        score = sum((b for b,_ in modules),Counter())
        for kind in ('z_serial','yz_2x2'):
            w,m = place(score,modules,40,3,kind)
            for entry in m['routes']:
                x,y,z = entry['entry']
                self.assertEqual(z%2,0)
                self.assertEqual(w[x-1,y,z],STONE)
                self.assertIn('facing=west',w[x,y,z])
                self.assertEqual(2*(entry['arrival_rt']+entry['delay_rt']+1),m['lead_gt'])
                if y:
                    self.assertIn('facing=west',w[x-2,y,0])
            self.assertEqual(any(r['deck_y'] for r in m['routes']),kind=='yz_2x2')

    def test_taps_cover_only_requested_calls(self):
        for calls,kind in (([0,20,47],'taps'),([0,20,47,67],'folded'),
                           ([0,20,47,83],'taps'),([0,20,47,83,126,180],'taps')):
            score = Counter((t,0,40) for t in calls)
            w,m = place(score,[(Counter({(0,0,40):1}),calls)],40,2)
            self.assertEqual(m['routes'][0]['replay'],kind)
            self.assertEqual(m['sites'][0][3],calls)
            if kind=='taps':
                z = m['routes'][0]['entry'][2]
                physical = [p for p,state in w.items() if p[0]==-7 and p[1]==0 and p[2]>=z
                            and 'repeater[facing=west' in state]
                self.assertEqual(len(physical),len(calls))

    def test_pulse_merging_is_rejected(self):
        for starts in ([0,8],[0,22,22],[1,20],[]):
            with self.assertRaises(ValueError):
                place(Counter(),[(Counter({(0,0,40):1}),starts)],40)

    def test_partial_voices_and_nonperiodic_timing(self):
        calls = [0,16,45,89]
        score = Counter({(27,0,56):1})
        for j,start in enumerate(calls):
            score[start+3,0,40] += 2
            score[start+3,0,43+j%2] += 1
        bank,rest = split_alternating(score,calls)
        self.assertEqual(rest,Counter({(27,0,56):1}))
        self.assertEqual(bank.expand(calls)+rest,score)
        self.assertEqual([v.total() for v,_ in bank.voices(calls)],[2,1,1])
        with self.assertRaises(ValueError):
            bank.expand(calls[:-1])
        w,m = place(score,[(bank,calls),(rest,[0])],40,4)
        gates = m['routes'][0]['bank']['gates']
        self.assertEqual(len(gates),2)
        self.assertTrue(all('mode=subtract' in w[p] for p in gates))
        self.assertEqual(m['shared_events'],12)

    def test_empty_branch_can_win_physical_selection(self):
        score = Counter()
        for t in range(0,48,12):
            score[t,0,40] += 2
            score[t+4,0,41] += 1
            if t%24==0:
                score[t,0,44] += 1
                score[t+2,0,45] += 1
        _,m = compile_multi(score,[])
        self.assertEqual(m['alternating_routes'],[0])
        self.assertEqual(m['routes'][0]['bank']['voice_boxes'],[3,2,0])
        self.assertEqual(m['shared_events'],score.total())

    def test_five_periods_and_duplicates(self):
        score = Counter((t*p,0,40+j) for j,p in enumerate((1,2,4,6,8)) for t in range(15))
        score[0,0,40] += 1
        bank,rest = split_finite(score,max_lanes=5)
        self.assertEqual(rest,Counter({(0,0,40):1}))
        self.assertEqual(bank.expand([0])+rest,score)
        _,m = place(score-rest,[(bank,[0])],40,2)
        self.assertEqual(len(m['sites']),6)
        self.assertEqual(m['finite_routes'],[0])
        self.assertEqual(m['shared_events'],75)

    def test_loop_candidate_can_win_and_even_tail_is_kept(self):
        score = Counter((t,0,40) for t in range(32))
        bank,rest = split_finite(score)
        self.assertEqual(rest,Counter({(31,0,40):1}))
        _,m = compile_multi(score,[])
        self.assertTrue(m['finite_routes'])
        self.assertEqual(len(m['sites']),3)
        self.assertEqual(m['shared_events'],31)

    def test_asymmetric_listener_measured_against_all_notes(self):
        sites = [(0,0,0,[]),(80,0,0,[]),(40,60,0,[])]
        center,radius = ear_radius(sites)
        self.assertGreater(radius,46)
        w = {(40,17,0):STONE}
        ear,actual = listening_position(w,sites,center,radius)
        self.assertLess(actual,46)
        self.assertEqual(actual,max(dist(ear,p[:3]) for p in sites))
        x,y,z = ear
        self.assertNotIn((x,round(y),z),w)
        self.assertNotIn((x,round(y)-1,z),w)
