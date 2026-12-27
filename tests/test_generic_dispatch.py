import unittest
from collections import Counter

from miaunoteblock.fractal.logic.generic_dispatch import compile_generic_exact_candidate


class GenericDispatchTests(unittest.TestCase):
    def score(self):
        score = Counter({(2, 3, 45): 1})
        # Two exact whole-column calls with a non-zero first activation, chords,
        # same-tick duplicate multiplicity, and an independent residual tail.
        for base in (7, 19):
            score[base, 0, 40] += 2
            score[base, 1, 44] += 1
            score[base + 1, 2, 36] += 1
            score[base + 2, 0, 47] += 2
        score[31, 4, 42] += 3
        return score

    def test_generic_exact_dispatch_is_physical_and_conservative(self):
        score = self.score()
        world, stats, program = compile_generic_exact_candidate(score, max_length=4)

        self.assertTrue(stats['physical_scheduler'])
        self.assertTrue(stats['generic_exact'])
        self.assertEqual(stats['scheduled_counter'], score)
        self.assertTrue(stats['event_count_exact'])
        self.assertEqual(stats['notes'], score.total())
        self.assertGreater(stats['residual_events'], 0)
        self.assertEqual(stats['residual_counter'], Counter({(2, 3, 45): 1, (31, 4, 42): 3}))

        self.assertTrue(any('copper_bulb[' in state for state in world.values()))
        self.assertTrue(any(state.startswith('minecraft:comparator') for state in world.values()))
        self.assertTrue(stats['dispatch_cells'])
        self.assertGreaterEqual(stats['address_bits'], 1)
        self.assertGreater(stats['coarse_repeaters'] + stats['fine_repeaters'], 0)

        shared_calls = [call.tick for call in program.calls if call.module_name.startswith('exact_')]
        self.assertTrue(shared_calls)
        self.assertGreater(min(shared_calls), 0)

        # Payload duplicates must remain duplicates so chords/unisons and same-tick
        # multiplicity survive physical note-bank lowering.
        shared_modules = [module for module in program.modules if module.name.startswith('exact_')]
        self.assertTrue(shared_modules)
        payload = Counter(event for module in shared_modules for event in module.payload)
        self.assertEqual(payload[(0, 0, 40)], 2)
        self.assertEqual(payload[(0, 1, 44)], 1)
        self.assertTrue(any(count > 1 for (_event, count) in payload.items()))
        self.assertIn('residual', {module.name for module in program.modules})


if __name__ == '__main__':
    unittest.main()
