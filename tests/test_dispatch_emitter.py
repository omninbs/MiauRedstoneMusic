import unittest

from miaunoteblock.fractal.logic.dispatch_emitter import emit_dispatch_program
from miaunoteblock.fractal.logic.dispatch_ir import DispatchCall, DispatchProgram, ModuleSpec
from miaunoteblock.fractal.logic.module_plan import build_variable_module_ir
from miaunoteblock.fractal.logic.variable_ir import compile_variable_candidate
from miaunoteblock.fractal.nbs import NotePoint, Song


class DispatchEmitterTests(unittest.TestCase):
    def program(self):
        modules = (
            ModuleSpec('A', payload=((0, 0, 40), (2, 0, 42)), duration=3),
            ModuleSpec('B', payload=((0, 1, 45),), duration=1),
            ModuleSpec('empty', payload=(), duration=1),
        )
        return DispatchProgram(
            modules=modules,
            calls=(DispatchCall(0, 'A'), DispatchCall(9, 'B'), DispatchCall(15, 'empty')),
            address_bits=2,
            coarse_step=4,
        )

    def test_emits_gray_t_cells_comparators_and_real_delays(self):
        world, stats = emit_dispatch_program(self.program())
        self.assertTrue(stats['physical_scheduler'])
        self.assertEqual(stats['circuit'], 'dispatch-program-physical')
        self.assertEqual([cell['gray_bits'] for cell in stats['dispatch_cells']],
                         [(0, 0), (1, 0), (1, 1)])
        self.assertEqual([(cell['coarse'], cell['fine']) for cell in stats['dispatch_cells']],
                         [(0, 0), (2, 1), (1, 2)])
        self.assertGreaterEqual(stats['coarse_repeaters'], 3)
        self.assertGreaterEqual(stats['fine_repeaters'], 2)
        bulbs = [state for state in world.values() if 'copper_bulb[' in state]
        comps = [state for state in world.values() if state.startswith('minecraft:comparator')]
        self.assertGreaterEqual(len(bulbs), 6)
        self.assertGreaterEqual(len(comps), 6)
        self.assertTrue(any('delay=4' in state for state in world.values()
                            if state.startswith('minecraft:repeater')))
        self.assertTrue(any('delay=1' in state for state in world.values()
                            if state.startswith('minecraft:repeater')))

    def test_rssk_support_and_note_headroom(self):
        world, _ = emit_dispatch_program(self.program())
        for (x, y, z), state in world.items():
            if (state.startswith('minecraft:repeater') or
                    state.startswith('minecraft:comparator') or
                    state.startswith('minecraft:redstone_wire') or
                    'face=floor' in state):
                self.assertIn((x, y - 1, z), world, (x, y, z, state))
            if state.startswith('minecraft:note_block'):
                self.assertNotIn((x, y + 1, z), world)
        # Comparator readout is adjacent to the non-conductive bulb; no dust is
        # used as though the bulb itself were a conductor.
        for (x, y, z), state in world.items():
            if 'copper_bulb[' not in state:
                continue
            self.assertTrue(any(
                world.get(p, '').startswith('minecraft:comparator')
                for p in ((x - 1, y, z), (x + 1, y, z), (x, y, z - 1), (x, y, z + 1))))

    def test_variable_exact_path_includes_physical_scheduler(self):
        notes = [NotePoint(t, 0, 40 + t % 3) for t in range(8)]
        notes += [NotePoint(20 + t, 0, 40 + t % 3) for t in range(5)]
        notes += [NotePoint(50, 1, 44)]
        song = Song('dispatch-emitter-variable', 10, 60, False, notes)
        ir = build_variable_module_ir(song, 0, 8, 20, 5, min_shared=5)
        world, stats = compile_variable_candidate(song, ir)
        self.assertTrue(world)
        self.assertTrue(stats['physical_scheduler'])
        self.assertEqual(stats['source_events'], len(notes))
        self.assertEqual(stats['notes'], len(notes))
        self.assertTrue(stats['event_count_exact'])
        self.assertTrue(any('copper_bulb[' in state for state in world.values()))
        self.assertTrue(any(state.startswith('minecraft:comparator') for state in world.values()))


if __name__ == '__main__':
    unittest.main()
