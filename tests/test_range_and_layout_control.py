import unittest

from miaunoteblock.fractal.nbs import normalize_note_key, load_song, pynbs
from tempfile import TemporaryDirectory
from pathlib import Path
from miaunoteblock.fractal.bricks import INSTRUMENT_PROPERTY, instrument_block


class RangeAndLayoutControlTests(unittest.TestCase):
    def test_pitch_normalization_preserves_pitch_class(self):
        for key in (0, 32, 58, 99):
            normalized, changed = normalize_note_key(key)
            self.assertTrue(33 <= normalized <= 57)
            self.assertEqual((normalized - 33) % 12, (key - 33) % 12)
            self.assertEqual(changed, normalized != key)

    def test_load_song_warns_and_folds_out_of_range_pitch(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'range.nbs'
            raw = pynbs.new_file()
            raw.layers = [pynbs.Layer(0)]
            raw.notes = [pynbs.Note(0, 0, 0, 10), pynbs.Note(1, 0, 16, 100)]
            raw.save(str(path))
            song = load_song(str(path), native_ticks=True)
            self.assertTrue(all(33 <= n.key <= 57 for n in song.notes))
            self.assertTrue(any(w['kind'] == 'pitch-folded' for w in song.warnings))

    def test_copper_ids_are_mapped(self):
        self.assertEqual(INSTRUMENT_PROPERTY[16], 'trumpet')
        self.assertEqual(INSTRUMENT_PROPERTY[19], 'trumpet_oxidized')
        self.assertIn('copper', instrument_block((16, 40, 100, 100), None))


if __name__ == '__main__':
    unittest.main()
