"""Offline score oracle regression tests; NBS bytes are held in memory."""
import io
import json
import sys
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

import pynbs

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from simulators.paper_verify.score20 import compare20, expected20, source_loss


def score(tempo, notes):
    # Only replace the file handle. Exercise the actual pynbs.read parser.
    song = pynbs.new_file(tempo=tempo)
    song.layers = [pynbs.Layer(0), pynbs.Layer(1)]
    song.notes = [pynbs.Note(*row) for row in notes]
    song.update_header(5)
    buf = io.BytesIO()
    pynbs.Writer(buf).encode_file(song, 5)
    return patch('builtins.open', side_effect=lambda *a, **kw: io.BytesIO(buf.getvalue()))


class Score20Tests(unittest.TestCase):
    def test_leading_rest_and_slice_after_half_up(self):
        # 16 TPS: ticks 2, 6, 10 become 2.5, 7.5, 12.5 gt.
        with score(16, [(2, 0, 0, 39), (6, 0, 1, 42), (10, 0, 3, 45)]):
            self.assertEqual(expected20('a'), Counter([(3, 0, 39), (8, 1, 42), (13, 3, 45)]))
            self.assertEqual(expected20('a', 1, 8), Counter([(2, 0, 39)]))
            self.assertEqual(expected20('a', 3, 4), Counter([(0, 0, 39)]))
            self.assertEqual(expected20('a', 8, 8), Counter())

    def test_unisons_and_nonstandard_notes(self):
        with score(12.5, [(3, 0, 21, 64), (3, 1, 21, 64)]):
            expected = expected20('a')
        self.assertEqual(expected, Counter({(5, 21, 64): 2}))
        result = compare20(expected, Counter([(108, 21, 64)]), [100], 3)
        self.assertEqual((result['missing'], result['extra'], result['first_delta_gt']), (1, 0, 0))
        json.dumps(result)

    def test_missing_intro(self):
        expected = Counter([(2, 0, 33), (4, 0, 35), (7, 0, 37)])
        actual = Counter([(114, 0, 35), (117, 0, 37)])
        result = compare20(expected, actual, [100], 10)
        self.assertEqual((result['missing'], result['extra'], result['first_delta_gt']), (1, 0, 2))
        self.assertEqual(result['missing_examples'][0]['gt'], 112)

    def test_early_extra_even_before_launch(self):
        actual = Counter([(99, 0, 33), (113, 0, 33)])
        result = compare20(Counter([(3, 0, 33)]), actual, [100], 10)
        self.assertEqual((result['missing'], result['extra'], result['first_delta_gt']), (0, 1, -14))

    def test_shifted_whole_score_is_not_aligned(self):
        expected = Counter([(3, 0, 33), (6, 2, 36)])
        for delta in (-1, 1):
            actual = Counter([(113 + delta, 0, 33), (116 + delta, 2, 36)])
            result = compare20(expected, actual, [100], 10)
            self.assertEqual((result['missing'], result['extra'], result['first_delta_gt']), (2, 2, delta))

    def test_overlapping_launches_and_silence(self):
        expected = Counter([(0, 0, 33), (2, 0, 33)])
        actual = Counter({(103, 0, 33): 1, (105, 0, 33): 2, (107, 0, 33): 1})
        result = compare20(expected, actual, [102, 100], 3)
        self.assertEqual((result['matched'], result['missing'], result['extra']), (4, 0, 0))
        silent = compare20(expected, Counter(), [100], 3)
        self.assertEqual(silent['missing'], 2)
        self.assertIsNone(silent['first_delta_gt'])

    def test_losses_exclude_preexisting_unisons(self):
        with score(16, [(1, 0, 0, 40), (1, 1, 0, 40), (2, 0, 0, 40)]):
            result = source_loss('a')
            self.assertEqual(source_loss('a', 2, 4)['notes'], 1)
        self.assertEqual((result['notes'], result['raw_onsets'], result['raw_tones']), (3, 2, 2))
        self.assertEqual(result['tps10']['merged_onsets'], 1)
        self.assertEqual(result['tps10']['merged_tones'], 1)
        self.assertEqual(result['tps20']['merged_onsets'], 0)
        self.assertEqual(result['tps20']['max_error_ms'], 25)
        json.dumps(result)


if __name__ == '__main__':
    unittest.main()
