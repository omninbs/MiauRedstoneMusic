"""Regression tests for compact wiring, independent of local NBS files."""
from collections import Counter
import re
import unittest

from miaunoteblock.fractal.logic.compact_main import build_main
from miaunoteblock.fractal.logic.dense_score import bands, prefix
from miaunoteblock.fractal.logic.copper_song import _base, _nb


class DenseScoreTests(unittest.TestCase):
    def test_narrow_pitch_and_triple_fallback(self):
        for voices, pitch in ((2, 2), (3, 3)):
            score = Counter((t,i,40) for t in range(0,240,5) for i in range(voices))
            sites = []
            world, _, stats = build_main(score, 24, 5, sites=sites, layer_pitch=3,
                                         tracks=bands(score, 320), narrow=True)
            self.assertEqual(stats['pitch'], pitch)
            self.assertGreater(stats['risers'], 0)
            self.assertEqual(Counter(t for *_, (t,) in sites), Counter(t for t,i,k in score.elements()))
            self.assertTrue(all((x,y+1,z) not in world for x,y,z,_ in sites))

    def test_registered_dense_reports_unsuitable_score(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from miaunoteblock.fractal import generate, generator_names, load_song
        from miaunoteblock.fractal.nbs import pynbs
        self.assertIn('dense', generator_names())
        with TemporaryDirectory() as folder:
            path = str(Path(folder)/'short.nbs')
            raw = pynbs.new_file()
            raw.layers = [pynbs.Layer(0)]
            raw.notes = [pynbs.Note(0, 0, 0, 45)]
            raw.save(path)
            result = generate(load_song(path), layout='dense')
            self.assertFalse(result.world)
            self.assertIn('strategy=lr-only', result.meta['error'])
            compact = generate(load_song(path), layout='dense',
                               options={'dense_strategy':'compact-only'})
            self.assertTrue(compact.world)
            self.assertEqual(compact.meta['circuit'], 'dense-compact')
            self.assertEqual(compact.meta['selection_strategy'], 'compact-only')
            self.assertEqual(len(compact.meta['sites']), 1)

    def test_rotating_lanes_preserve_unisons_and_chords(self):
        notes = Counter({(0, 1, 35): 1, (106, 1, 39): 2, (107, 2, 36): 1,
                         (320, 0, 40): 7, (483, 3, 45): 2, (5042, 4, 44): 4})
        rows = bands(notes, 320, 213)
        self.assertEqual(len(rows), 3)
        self.assertEqual([t for t, _ in rows[0]][:2], [0, 106])
        self.assertEqual(rows[1][0][0], 107)
        restored = Counter()
        for row in rows:
            self.assertEqual([t for t, _ in row], sorted(set(t for t, _ in row)))
            for t, chord in row:
                self.assertTrue(1 <= len(chord) <= 3)
                restored.update((t, i, k) for i, k in chord)
        self.assertEqual(restored, notes)
        self.assertEqual(bands(Counter(), 320), [])
        with self.assertRaises(ValueError):
            bands(notes, 0)

    def test_shared_delay_matches_physical_diodes(self):
        for initial, delay in ((None, 5), (70, 22)):
            with self.subTest(initial=initial):
                body = Counter({(978, 1, 44): 2, (1080, 1, 39): 3, (1080, 2, 42): 2})
                if initial is not None:
                    body[initial, 15, 56] += 1
                original = body.copy()
                w, early, tail, shift = prefix(body, 59, delay)
                self.assertEqual(body, original)
                delays = {p: int(re.search(r'delay=(\d+)', state)[1])
                          for p, state in w.items() if 'repeater[' in state}
                self.assertEqual(sum(delays.values()) + 3, shift + delay)
                self.assertEqual(len(early), int(initial is not None))
                if early:
                    x, y, z, times = early[0]
                    self.assertEqual(times, [initial])
                    self.assertEqual(sum(delays[j, y, z] for j in range(1, x)), initial + delay)
                    self.assertEqual(w[x, y, z], _nb((15, 56)))
                    self.assertNotIn((x, y + 1, z), w)
                    original[initial, 15, 56] -= 1
                self.assertEqual(Counter({(t+shift, i, k): n for (t, i, k), n in tail.items()}), +original)
                self.assertGreaterEqual(min(tail)[0], 0)

    def test_prefix_rejects_unroutable_early_chord(self):
        with self.assertRaises(ValueError):
            prefix(Counter({(30, 1, 44): 2, (1200, 2, 44): 3}), 59, 5)

    def test_fold_long_rest_without_losing_any_note(self):
        score = Counter({(0, 0, 40): 1, (810, 1, 41): 2, (1620, 3, 45): 1,
                         (1620, 0, 45): 2, (2440, 6, 37): 1})
        rows = bands(score, 320)
        plain = build_main(score, 59, 5, layer_pitch=3, tracks=rows)[2]
        sites = []
        w, _, stats = build_main(score, 59, 5, layer_pitch=3, tracks=rows,
                                 fold_wait=90, sites=sites)
        self.assertGreater(stats['conveyor_loops'], 0)
        self.assertGreater(stats['saved_slices'], 0)
        self.assertLess(stats['volume'], plain['volume'])
        self.assertEqual(Counter((t, w[x,y,z], w[x,y-1,z]) for x,y,z,(t,) in sites),
                         Counter((t, _nb((i,k)), _base((i,k))) for t,i,k in score.elements()))
        self.assertTrue(all((x,y+1,z) not in w for x,y,z,_ in sites))
        self.assertTrue(all((x,y-1,z) in w for (x,y,z),s in w.items()
                            if 'wire[' in s or 'repeater[' in s or s=='minecraft:sand'))
