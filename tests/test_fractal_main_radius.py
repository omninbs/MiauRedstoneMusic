import io
import json
import unittest
from contextlib import redirect_stdout, redirect_stderr
from unittest.mock import patch

from miaunoteblock.fractal.__main__ import main
from miaunoteblock.fractal.generators.base import GenerationResult
from miaunoteblock.fractal.nbs import NotePoint, Song


class FractalRadiusCliTests(unittest.TestCase):
    def setUp(self):
        self.song = Song(path='fixture.nbs', tempo=10.0, length=8, loop=False,
                         notes=[NotePoint(0, 0, 40)], layer_count=1)

    def run_cli(self, radius, *flags):
        output = io.StringIO()
        errors = io.StringIO()
        result = GenerationResult('dense', {(0, 0, 0): 'minecraft:stone'},
                                  [(-2, 0, 0)],
                                  {'radius': radius, 'circuit': 'fixture',
                                   'lever': (-2, 0, 0), 'sound_lead_gt': 1,
                                   'tick_rate': 20})
        with patch('miaunoteblock.fractal.__main__.load_song', return_value=self.song), \
             patch('miaunoteblock.fractal.__main__.generate', return_value=result) as generate, \
             patch('miaunoteblock.fractal.__main__.save_schem') as save, \
             patch('builtins.input', side_effect=AssertionError('must not prompt')), \
             redirect_stdout(output), redirect_stderr(errors):
            code = main(['fixture.nbs', '--layout', 'dense', '--json', *flags])
        return code, json.loads(output.getvalue()) if output.getvalue().strip() else None, save, generate, errors.getvalue()

    def test_just_inside_radius_saves_by_default(self):
        code, data, save, _generate, _errors = self.run_cli(45.999)
        self.assertEqual(code, 0)
        self.assertTrue(data['saved'])
        save.assert_called_once()

    def test_radius_boundary_is_rejected_without_force_and_without_prompt(self):
        code, data, save, _generate, errors = self.run_cli(46.0)
        self.assertEqual(code, 4)
        self.assertFalse(data['saved'])
        self.assertEqual(data['error'], 'over-listening-radius; pass --force to save')
        save.assert_not_called()
        self.assertIn('--force', errors)

    def test_force_saves_over_radius_structure(self):
        code, data, save, generate, _errors = self.run_cli(60.0, '--force')
        self.assertEqual(code, 0)
        self.assertTrue(data['saved'])
        save.assert_called_once()
        self.assertTrue(generate.call_args.args[2]['allow_over_radius'])

    def test_no_save_reports_over_radius_without_force(self):
        code, data, save, _generate, _errors = self.run_cli(60.0, '--no-save')
        self.assertEqual(code, 0)
        self.assertNotIn('saved', data)
        save.assert_not_called()


if __name__ == '__main__':
    unittest.main()
