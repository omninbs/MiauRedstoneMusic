import unittest

from miaunoteblock.fractal.logic.dispatch_ir import (
    DispatchCall, DispatchProgram, ModuleSpec, gray_bits, gray_decode, gray_encode,
)
from miaunoteblock.fractal.logic.copper_scheduler import (
    decompose_delay, schedule_calls, simulate_t_state, simulate_t_trigger,
)


class DispatchIRTests(unittest.TestCase):
    def test_gray_three_bit_addresses(self):
        self.assertEqual([gray_encode(i) for i in range(8)], [0, 1, 3, 2, 6, 7, 5, 4])
        self.assertEqual([gray_decode(gray_encode(i)) for i in range(8)], list(range(8)))
        self.assertEqual(gray_bits(5, 3), (1, 1, 1))

    def test_calls_are_sorted_and_consecutive_calls_are_flagged(self):
        modules = tuple(ModuleSpec(chr(65 + i), payload=(i,)) for i in range(3))
        program = DispatchProgram(modules, (DispatchCall(4, "B"), DispatchCall(0, "A"), DispatchCall(1, "C")), address_bits=3)
        scheduled = schedule_calls(program)
        self.assertEqual([entry.tick for entry in scheduled], [0, 1, 4])
        self.assertEqual([entry.address for entry in scheduled], [0, 2, 1])
        self.assertTrue(scheduled[1].requires_falling_edge)
        self.assertEqual([entry.gray_address for entry in scheduled], [0, 3, 1])

    def test_reset_and_copper_edge_semantics(self):
        # A sustained high signal toggles once; the next rising edge needs a low.
        result = simulate_t_trigger((True, True, False, True, False))
        self.assertEqual(result.rising_edges, (0, 3))
        self.assertEqual(result.final_state, 0)
        # Adjacent activation ticks merge into one high pulse, so only one toggle.
        adjacent = simulate_t_state((0, 1), end_tick=3)
        self.assertEqual(adjacent.rising_edges, (0,))
        # A reset restores the initial state at its tick.
        reset = simulate_t_state((0, 2), reset_tick=3, end_tick=5)
        self.assertEqual(reset.final_state, 0)
        self.assertEqual(reset.states[3], 0)

    def test_coarse_fine_delay(self):
        self.assertEqual(decompose_delay(0), (0, 0))
        self.assertEqual(decompose_delay(9), (2, 1))
        self.assertEqual(decompose_delay(15, 4).coarse, 3)
        self.assertEqual(decompose_delay(15, 4).fine, 3)


if __name__ == "__main__":
    unittest.main()
