import io
import json
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from miaunoteblock.fractal.__main__ import main
from miaunoteblock.fractal.nbs import NotePoint, Song


class FractalAnalyzeCliTests(unittest.TestCase):
    def test_analyze_exposes_verified_module_and_trigger_candidates(self):
        notes = [
            NotePoint(base + k, 0, 40 + k % 2)
            for base in (0, 20)
            for k in range(8)
        ]
        song = Song(path='repeat.nbs', tempo=10.0, length=28, loop=False,
                    notes=notes, layer_count=1)
        output = io.StringIO()
        with patch('miaunoteblock.fractal.__main__.load_song', return_value=song), \
                redirect_stdout(output):
            code = main(['repeat.nbs', '--analyze'])
        self.assertEqual(code, 0)
        report = json.loads(output.getvalue())
        plan = report['module_plan']
        self.assertTrue(plan['verification']['exact'])
        self.assertEqual(plan['verification']['matched'], len(notes))
        self.assertTrue(plan['modules'])
        module = plan['modules'][0]
        self.assertEqual(module['state_model']['kind'], 'T-cycle')
        names = {candidate['name'] for candidate in module['trigger_candidates']}
        self.assertIn('independent-lr-triggers', names)
        self.assertIn('lr-delayed-binary', names)
        self.assertIn('lr-sync-cell', names)
        self.assertTrue(all('estimate_kind' in c for c in module['trigger_candidates']))


if __name__ == '__main__':
    unittest.main()
