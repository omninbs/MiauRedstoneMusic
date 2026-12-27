import unittest
from collections import Counter
from miaunoteblock.fractal.nbs import NotePoint, Song
from miaunoteblock.fractal.logic.module_plan import build_variable_module_ir
from miaunoteblock.fractal.logic.variable_ir import (expand_variable_branch_ir,
    build_physical_branch_candidates, build_shared_branch_blueprint,
    compile_variable_candidate)
from miaunoteblock.fractal.logic.lr_variants import branch_candidates


class VariableIrTests(unittest.TestCase):
    def test_branch_candidates_integrate_variable_ir(self):
        notes = [NotePoint(t, 0, 40 + t % 3) for t in range(8)]
        notes += [NotePoint(20+t, 0, 40+t % 3) for t in range(5)]
        song = Song('memory', 10, 30, False, notes)
        candidates = branch_candidates(song)
        self.assertGreater(candidates['variable_candidate_count'], 0)
        self.assertTrue(candidates['variable'])
        candidate = candidates['variable'][0]
        self.assertTrue(candidate['verified'])
        self.assertEqual(candidate['kind'], 'variable-lr-branch')
        self.assertTrue(candidate['shared_blueprint']['shared_hardware'])
        self.assertGreater(candidate['matched_events'], 0)
        self.assertTrue(all('world' not in item for item in candidate['physical_candidates']))

    def test_physical_candidates_split_dense_chords_into_parallel_lanes(self):
        notes = [NotePoint(t, 0, 35 + t) for t in range(6)]
        notes += [NotePoint(20+t, 0, 35+t) for t in range(4)]
        # Add four simultaneous voices in the shared motif: the physical
        # candidate must use more than one 3-wide lane and retain every box.
        notes += [NotePoint(t, i, 40+i) for t in range(6) for i in range(1, 7)]
        notes += [NotePoint(20+t, i, 40+i) for t in range(4) for i in range(1, 7)]
        song = Song('dense-chord', 10, 30, False, notes)
        ir = build_variable_module_ir(song, 0, 6, 20, 4, min_shared=4, physical=True)
        self.assertIsNotNone(ir)
        candidate = ir['physical_candidates'][0]
        self.assertGreaterEqual(candidate['report']['lanes'], 2)
        self.assertGreater(candidate['report']['note_blocks'], 12)

    def test_variable_candidate_compiles_to_exact_lr_tap_program(self):
        notes = [NotePoint(t, 0, 40+t % 3) for t in range(8)]
        notes += [NotePoint(20+t, 0, 40+t % 3) for t in range(5)]
        # Residual event outside the variable calls must still be scheduled.
        notes += [NotePoint(50, 1, 44)]
        song = Song('compile-variable', 10, 60, False, notes)
        ir = build_variable_module_ir(song, 0, 8, 20, 5, min_shared=5)
        world, stats = compile_variable_candidate(song, ir)
        self.assertTrue(world)
        self.assertEqual(stats['circuit'], 'dense-lr-variable-program')
        self.assertEqual(stats['source_events'], len(notes))
        self.assertEqual(stats['notes'], len(notes))
        self.assertTrue(stats['event_count_exact'])
        self.assertEqual(stats['empty_branch_count'], 1)
        self.assertGreater(stats['blocks'], 0)

    def test_variable_program_preserves_chords_over_three_notes(self):
        notes = [NotePoint(t, inst, 40+inst) for t in range(6) for inst in range(6)]
        notes += [NotePoint(20+t, inst, 40+inst) for t in range(4) for inst in range(6)]
        song = Song('parallel-variable', 10, 30, False, notes)
        ir = build_variable_module_ir(song, 0, 6, 20, 4, min_shared=4)
        world, stats = compile_variable_candidate(song, ir)
        self.assertTrue(world)
        self.assertEqual(stats['notes'], len(notes))
        self.assertTrue(stats['event_count_exact'])
        self.assertGreater(stats['blocks'], len(notes))

    def test_ir_keeps_variable_tails_and_empty_branch(self):
        notes = [NotePoint(t, 0, 40 + t % 3) for t in range(8)]
        notes += [NotePoint(20+t, 0, 40+t % 3) for t in range(5)]
        song = Song('memory', 10, 30, False, notes)
        ir = build_variable_module_ir(song, 0, 8, 20, 5, min_shared=5)
        self.assertIsNotNone(ir)
        self.assertEqual(ir['kind'], 'variable-lr-branch')
        self.assertEqual(len(ir['branches']), 2)
        self.assertEqual(ir['branches'][1]['tail']['empty'], True)
        self.assertEqual(ir['branches'][0]['tail']['length'], 3)
        expanded = expand_variable_branch_ir(ir)
        expected = Counter((n.tick, n.instrument, n.key, n.velocity, n.panning,
                            n.layer, getattr(n, 'pitch', 0)) for n in notes)
        self.assertEqual(expanded, expected)
        self.assertEqual(ir['trigger']['kind'], 'T-cycle')
        physical = build_physical_branch_candidates(ir)
        self.assertEqual(len(physical), 2)
        self.assertFalse(physical[0]['empty_tail'])
        self.assertTrue(physical[1]['empty_tail'])
        self.assertTrue(all(item['world'] for item in physical))
        blueprint = build_shared_branch_blueprint(ir)
        self.assertTrue(blueprint['shared_hardware'])
        self.assertEqual(blueprint['shared']['columns'], 5)
        self.assertTrue(any(tail['empty'] for tail in blueprint['tails']))
        self.assertEqual(blueprint['collisions'], False)


if __name__ == '__main__':
    unittest.main()
