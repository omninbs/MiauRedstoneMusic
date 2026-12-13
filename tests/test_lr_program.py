import random
import sys
import unittest
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from miaunoteblock.fractal.logic.program import compile_clip, compile_program, _paired, voice_program
from miaunoteblock.fractal.nbs import NotePoint, Song


class ProgramTests(unittest.TestCase):
    def test_pulse_recovery(self):
        for gap, limit in [(6, 2), (7, 3), (8, 3), (9, 4)]:
            bank = {'A': [(0, 0, 40), (24, 1, 42)]}
            w, m = compile_program(bank, [(gap, 'A'), (0, 'A')])
            self.assertEqual(m['routes'][0]['cap_rt'], limit)
            delays = [int(b.split('delay=')[1][0]) for (x, y, z), b in w.items()
                      if 'repeater' in b and z == 6]
            self.assertEqual(sum(delays), 24)
            self.assertEqual(max(delays), limit)

    def test_simultaneous_and_close_calls(self):
        bank = {'X': [(0, 0, 33)] * 2, 'Y': [(0, 3, 46)]}
        calls = [(0, 'X'), (0, 'X'), (1, 'X'), (1, 'Y'), (6, 'X')]
        w, m = compile_program(bank, calls)
        self.assertEqual(m['notes'], 9)
        self.assertEqual(sum('note_block' in b for b in w.values()), 7)
        self.assertEqual(len(m['routes']), 4)
        for r in m['routes']:
            path = 1 + r['spine_rt'] + r['delay_rt'] + 3 + r['fan_rt']
            self.assertEqual(2*path, m['lead_gt'] + 2*r['starts'][0])

    def test_reconstruction(self):
        rng = random.Random(17)
        for _ in range(100):
            events = sorted((rng.randrange(32), rng.randrange(2), rng.randrange(33, 37))
                            for _ in range(100))
            bank, calls = _paired(events, rng.randrange(6, 12))
            self.assertEqual(Counter(events), Counter((t+off, i, k)
                             for t, a in calls for off, i, k in bank[a]))

    def test_cost(self):
        report = {'voices': [{'activation_ticks': [2, 18]}]}
        for length, choice in [(1, 'linear'), (16, 'lag_16')]:
            notes = [NotePoint(t+j, 0, 33+j) for t in (2, 18) for j in range(length)]
            w, m = compile_clip(Song('test', 10, 34, False, notes), 2, 34, report)
            self.assertEqual(m['choice'], choice)
            self.assertEqual(len(w), min(m['costs'].values()))
            self.assertEqual(m['notes'], 2*length)

    def test_invalid(self):
        for calls in ([], [(0, 'B')], [(-1, 'A')], [(1.1, 'A')]):
            with self.assertRaises(ValueError):
                compile_program({'A': [(0, 0, 40)]}, calls)
        with self.assertRaises(ValueError):
            voice_program({'voices': []}, [-1])


if __name__ == '__main__':
    unittest.main()
