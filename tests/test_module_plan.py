"""LR 模块独立回放及原谱入口测试；不需要游戏或外部谱文件。"""
from collections import Counter
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import pynbs

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from miaunoteblock.fractal.logic.lr_fit import analyze_lr, optimize_song
from miaunoteblock.fractal.logic.module_plan import (
    build_variable_module_ir, compare_module, discover_module_candidate,
    expand_module_plan, plan_modules)
from miaunoteblock.fractal.nbs import NotePoint, Song


def phrase(starts=(602, 917), length=24):
    return Song('memory', 25, max(starts)+length+12, False,
                [NotePoint(a+k, 0, 33+k, velocity=93-i, layer=i)
                 for i, a in enumerate(starts) for k in range(length)])


class ModulePlanTest(unittest.TestCase):
    def test_positions_and_chord_multiplicity(self):
        s = phrase()
        for k in (0, 5, 23):
            s.notes[24+k] = NotePoint(917+k, 1, 45)
        s.notes += [NotePoint(a+10, 2, 38, layer=i) for a, copies in ((602, 2), (917, 3))
                    for i in range(2, 2+copies)]
        m = compare_module(s, [602, 917], 24)
        self.assertEqual([(r['position'], r['kind']) for r in m['regions']], [
            ('front', 'replace'), ('middle', 'replace'), ('middle', 'supplement'), ('back', 'replace')])
        self.assertTrue(m['multiple_middle'])
        self.assertEqual([e[3] for e in m['events'] if e[1] == 2], [[0, 1], [0, 1], [1]])
        self.assertEqual(m['cost']['saved_notes'], 23)
        self.assertEqual(m['cost']['source_notes'], 53)
        self.assertEqual(m['cost']['net_blocks'], m['cost']['straight_blocks']-m['cost']['estimated_blocks'])

    def test_late_phrase_and_tail(self):
        s = phrase()
        s.notes += [NotePoint(6, 3, 42), NotePoint(1877, 4, 43)]
        s.notes[31] = NotePoint(924, 2, 36)
        plan = json.loads(json.dumps(analyze_lr(s)['module_plan']))
        self.assertEqual(plan['ticks'], 1878)
        self.assertIn([602, 917], [m['activation_ticks'] for m in plan['modules']])
        self.assertEqual(expand_module_plan(plan), Counter((n.tick, n.instrument, n.key) for n in s.notes))
        self.assertEqual(plan['verification']['matched'], 50)
        self.assertIn('state_model', plan['modules'][0])
        self.assertTrue(all(m['cost']['net_blocks'] > 0 for m in plan['modules']))
        self.assertEqual(sum(plan['candidate_status'].values()), plan['candidate_count'])

    def test_filter_and_three_calls(self):
        s = phrase((0, 56, 205))
        plan = plan_modules(s, seeds=[([0, 56, 205], 24)])
        m, = plan['modules']
        self.assertEqual(plan['minimum_lead_gt'], 4)
        self.assertEqual(m['filter_inputs_gt'], [-4, 108, 406])
        self.assertEqual(m['filter_delay_gt'], 4)
        self.assertEqual(expand_module_plan(plan, detailed=True),
                         Counter((n.tick, *n.tone, n.layer, 0) for n in s.notes))
        m['filter_inputs_gt'][0] += 1
        with self.assertRaises(ValueError):
            expand_module_plan(plan)
        with self.assertRaises(ValueError):
            compare_module(s, [4, 5], 24)

    def test_variable_module_ir_can_attach_branch_templates(self):
        s = phrase((0, 20), 8)
        ir = build_variable_module_ir(s, 0, 8, 20, 6, min_shared=4, physical=True)
        self.assertEqual(ir['kind'], 'variable-lr-branch')
        self.assertEqual(len(ir['physical_candidates']), 2)
        self.assertTrue(any(c['empty_tail'] for c in ir['physical_candidates']))

    def test_discover_module_candidate_unequal_fragments(self):
        notes = [NotePoint(t, 0, key) for t, key in enumerate((50, 51, 33, 34, 35, 36, 60))]
        notes += [NotePoint(20+i, 0, key) for i, key in enumerate((70, 33, 34, 35, 36))]
        s = Song('memory', 25, 30, False, notes)
        candidate = discover_module_candidate(s, 0, 7, 20, 5, min_shared=4)
        self.assertIsNotNone(candidate)
        self.assertEqual(candidate['window'], ([2, 21], 4))
        self.assertEqual(candidate['tail_a']['length'], 1)
        self.assertFalse(candidate['tail_a']['empty'])
        self.assertEqual(candidate['tail_b']['length'], 0)
        self.assertTrue(candidate['tail_b']['empty'])
        self.assertEqual(compare_module(s, [2, 21], 4)['activation_ticks'], [2, 21])

    def test_template_capacity(self):
        from miaunoteblock.fractal.logic.templates import get, parallel_capacity
        self.assertEqual(parallel_capacity('LR-并轨附加-并列3-2.schem'), 3)
        self.assertEqual(parallel_capacity('LR-并轨附加-并列12-1'), 12)
        self.assertEqual(get('LR5').report()['parallel_capacity'], 1)
        self.assertIsNone(parallel_capacity('LR-调度器-元胞自动机规则90'))

    def test_parallel_duplicates_and_cost(self):
        s = phrase()
        for peak, capacity, copies in [(2,2,1), (3,3,1), (4,2,2), (5,3,2)]:
            s.notes.append(NotePoint(917+6, 0, 39))
            m = compare_module(s, [602,917], 24)
            r, = m['regions']
            self.assertEqual((r['peak_notes'],r['parallel_capacity'],r['parallel_copies']),
                             (peak,capacity,copies))
            self.assertIn(f'并列{capacity}',r['template'])
            self.assertEqual(m['cost']['capacity_overhead'],7*(copies-1))
            self.assertEqual(m['cost']['gates'],4*copies)
        plan = plan_modules(s,seeds=[([602,917],24)])
        self.assertEqual(expand_module_plan(plan), Counter((n.tick,n.instrument,n.key) for n in s.notes))

    def test_measured_strategy_cost_changes_profit(self):
        s = phrase((0, 20), 8)
        baseline = plan_modules(s, seeds=[([0, 20], 8)])
        penalized = plan_modules(s, seeds=[([0, 20], 8)],
                                 strategy_costs={'module': 9999})
        self.assertEqual(len(baseline['modules']), 1)
        self.assertFalse(penalized['modules'])
        varied = phrase((0, 20), 8)
        varied.notes[1] = type(varied.notes[1])(1, 0, 40)
        alternative = plan_modules(varied, seeds=[([0, 20], 8)], strategy_costs={
            'by_region': {'front': {'lr-branch': {'measured':True,'blocks':50}, 'lr-delayed-binary': {'measured':True,'blocks':12}},
                          '后端分支-替换': {'lr-branch': {'measured':True,'blocks':50}, 'lr-delayed-binary': {'measured':True,'blocks':12}},
                          'frontend': {'lr-branch': {'measured':True,'blocks':50}, 'lr-delayed-binary': {'measured':True,'blocks':12}},
                          'replace': {'lr-branch': {'measured':True,'blocks':50}, 'lr-delayed-binary': {'measured':True,'blocks':12}}}})
        # Expensive legacy front-branch is displaced by the cheaper counter candidate.
        candidate = next(c for c in alternative['candidates'] if c['activation_ticks']==[0,20])
        chosen = candidate['cost']['chosen_physical_strategies']
        self.assertEqual(chosen[0]['family'], 'lr-delayed-binary')
        measured = plan_modules(varied, seeds=[([0,20],8)], strategy_costs={
            'trigger_costs': {'sync-cell': {'measured': True, 'blocks': 4},
                              'counter': {'measured': False, 'blocks': 1}}})
        measured_candidate = next(c for c in measured['candidates'] if c['activation_ticks']==[0,20])
        self.assertEqual(measured_candidate['cost']['trigger_strategy'], 'sync-cell')
        self.assertEqual(measured_candidate['cost']['trigger_strategy_blocks'], 4)
        self.assertEqual(expand_module_plan(penalized),
                         Counter((n.tick,n.instrument,n.key) for n in s.notes))

    def test_unknown_capacity_keeps_remaining_notes(self):
        s = phrase((0,20), 8)
        s.notes.append(NotePoint(22,0,45))
        with patch('miaunoteblock.fractal.logic.module_plan._CAPACITIES', {}):
            plan = plan_modules(s,seeds=[([0,20],8)])
        self.assertEqual(plan['candidate_status']['unknown_capacity'], 1)
        self.assertEqual(len(plan['residual']),17)

    def test_no_profit(self):
        s = phrase((5, 17), 2)
        s.notes[-1] = NotePoint(18, 1, 42)
        plan = plan_modules(s, seeds=[([5, 17], 2)])
        self.assertFalse(plan['modules'])
        self.assertEqual(plan['candidate_status'], {'not_profitable': 1})
        self.assertEqual(len(plan['residual']), 4)

    def test_nbs_decompose_entry(self):
        file = pynbs.new_file(tempo=25)
        file.layers = [pynbs.Layer(0), pynbs.Layer(1)]
        file.notes = [pynbs.Note(a+k, i, 0, 33+k, velocity=75+i, panning=0, pitch=i*15)
                      for i, a in enumerate((5, 83)) for k in range(12)]
        file.notes.append(pynbs.Note(1551, 0, 21, 64, velocity=0, pitch=-10))
        file.update_header(5)
        data = io.BytesIO()
        pynbs.Writer(data).encode_file(file, 5)
        for rate in (None, 10):
            text = io.StringIO()
            def opened(path, mode, **kwargs):
                if 'r' in mode:
                    return io.BytesIO(data.getvalue())
                return io.BytesIO() if 'b' in mode else text
            with patch('builtins.open', side_effect=opened), patch('os.makedirs'), patch.object(text, 'close'):
                report = optimize_song('in.nbs', tick_rate=rate)
                plan = json.loads(text.getvalue())['module_plan']
            self.assertEqual(report['ticks'], 95 if rate is None else 39)
            self.assertEqual(plan['ticks'], 1552)
            expected = Counter((n.tick, n.instrument, n.key, n.velocity, n.panning, n.layer, n.pitch)
                               for n in file.notes)
            self.assertEqual(expand_module_plan(plan, detailed=True), expected)


if __name__ == '__main__':
    unittest.main()
