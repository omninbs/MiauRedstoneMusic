import unittest
from collections import Counter
from unittest.mock import patch

from miaunoteblock.fractal.generators.dense import compact_full


class RadiusPolicyTests(unittest.TestCase):
    @staticmethod
    def fake_build(score, width, *, sites, layer_pitch):
        sites.append([0, 0, 0, [0]])
        return ({(0, 0, 0): 'minecraft:note_block[instrument=harp,note=0,powered=false]'},
                0, {})

    def test_compact_rejects_over_radius_without_force_and_keeps_force_escape(self):
        score = Counter({(0, 0, 40): 1})
        with patch('miaunoteblock.fractal.logic.compact_main.build_main',
                   side_effect=self.fake_build), \
             patch('miaunoteblock.fractal.logic.phase20._central_launch', return_value=((0, 0, 0), 0)), \
             patch('math.dist', side_effect=lambda a, b: 47.0):
            with self.assertRaisesRegex(ValueError, '布线失败'):
                compact_full(score, 1)
        with patch('miaunoteblock.fractal.logic.compact_main.build_main',
                   side_effect=self.fake_build), \
             patch('miaunoteblock.fractal.logic.phase20._central_launch', return_value=((0, 0, 0), 0)), \
             patch('math.dist', side_effect=lambda a, b: 47.0):
            _world, meta = compact_full(score, 1, allow_over_radius=True)
            self.assertGreaterEqual(meta['radius'], 46)


if __name__ == '__main__':
    unittest.main()
