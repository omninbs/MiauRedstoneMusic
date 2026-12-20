import unittest
from collections import Counter

from miaunoteblock.fractal.logic.frequent import Bank, roll
from miaunoteblock.fractal.logic.infill import feed, middle
from miaunoteblock.fractal.logic.long_score import render


def fixture(residual):
    opening = Bank(0, 80, Counter(), [])
    approach = Bank(800, 80, Counter(), [])
    return (160, 1000, residual, Counter(), Counter(), opening, None, approach, Counter(), {})


class InfillTests(unittest.TestCase):
    def test_middle_uses_only_unallocated_columns_inside_window(self):
        score = Counter({(t+offset, 1, 33+j): 2
                         for offset in (0, 137) for j,t in enumerate(range(200, 240, 5))})
        # A stronger match in the opening must not steal the middle port.
        for j in range(12):
            for offset in (0, 70): score[4*j+offset, 2, 33+j] = 3
        residual = score.copy()
        residual[205, 1, 34] -= 1
        original = residual.copy()
        bank, audit = middle(score, fixture(residual))
        self.assertEqual(residual, original)
        self.assertEqual(audit['window'], [160, 800])
        self.assertEqual((bank.gap, bank.notes.total()), (137, 15))
        self.assertEqual(bank.runs, [[200, 235, 8]])
        self.assertEqual(bank.notes[205, 1, 34], 1)
        self.assertEqual(residual-bank.expanded()+bank.expanded(), original)
        self.assertTrue(all(160 <= t < 800 for t in roll(bank.expanded())))

    def test_rejects_excess_polyphony_and_empty_region(self):
        score = Counter({(t+offset, 1, 33+j): 7 for offset in (0, 128)
                         for j,t in enumerate(range(200, 230, 5))})
        with self.assertRaisesRegex(ValueError, 'two-track'):
            middle(score, fixture(score))
        with self.assertRaisesRegex(ValueError, 'empty middle'):
            middle(score, fixture(Counter()))

    def test_feed_direct_and_folded_delays(self):
        for gap in (32, 137, 192, 360):
            w = {}
            pos, lag = feed(w, gap)
            self.assertEqual((pos,lag), ((0,31,8),16))
            # This shelf has a direct 1rt path at x=-5 and the longer
            # eastward switchback. Include both entry and return diodes.
            delays = {(x,z): int(state.split('delay=')[1][0])
                      for (x,y,z),state in w.items() if y==9 and x>-5 and 4<=z<=6
                      and state.startswith('minecraft:repeater[')}
            self.assertEqual(sum(delays.values()), gap+1)
            self.assertIn('delay=1', w[-5,9,5])
            self.assertNotIn(pos, w)

    def test_rejects_reuse_of_spent_event(self):
        bad = Bank(0, 192, Counter({(400,0,45): 1}), [])
        with self.assertRaisesRegex(ValueError, 'outside residual'):
            render(Counter(), 2000, 160, 1000, mined=fixture(Counter()), infill=bad)
