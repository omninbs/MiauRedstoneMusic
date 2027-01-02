"""Offline inventory and physical wiring checks against the supplied LR schematics."""
from pathlib import Path
import unittest
from unittest.mock import patch

from miaunoteblock.fractal.logic.templates import (
    LR, LR_NAMES, LR_ALIASES, SCHEM_DIR, available, get, _resolve)
from miaunoteblock.fractal.logic.physical import loop_pair


class LRModules(unittest.TestCase):
    def test_inventory(self):
        names = sorted(p.stem for p in SCHEM_DIR.glob('LR-*.schem'))
        self.assertEqual(len(names), 23)
        parallel = get('LR-循环触发-多并列音符-奇数时长')
        shutter = get('LR-循环触发-逻辑-活塞遮挡-奇数时长')
        self.assertTrue(any(y>0 and 'redstone_wire' in s
                            for (x,y,z),s in parallel.blocks.items()))
        self.assertTrue(any('sticky_piston' in s for s in shutter.blocks.values()))
        self.assertIn('LR-信号传输-折叠结构-宽2', names)
        self.assertIn('LR-延迟器-比较器的红石信号延迟递减', names)
        self.assertEqual(available(), names)
        self.assertEqual(list(LR.keys()), names)
        self.assertEqual(list(LR_NAMES), names)
        for name in names:
            with self.subTest(name=name):
                self.assertIn(name, LR)
                t = get(name)
                self.assertEqual(t.name, name)
                axes = list(zip(*t.blocks))
                self.assertEqual(tuple(map(min, axes)), (0, 0, 0))
                self.assertEqual(tuple(max(a)+1 for a in axes), t.size)
                self.assertEqual(t.notes, tuple(sorted(p for p, s in t.blocks.items()
                                                       if s.startswith('minecraft:note_block['))))
        self.assertNotIn('LR-missing', LR)
        with self.assertRaises(FileNotFoundError):
            get('LR-missing')

    def test_old_names(self):
        old = {f'LR{i}' for i in range(1, 11)} | {'LR-2jz', 'LR-Loop-11gt', 'LR-Loop-14gt', '成品2'}
        self.assertEqual(set(LR_ALIASES), old)
        for alias, name in LR_ALIASES.items():
            with self.subTest(alias=alias):
                self.assertIn(alias, LR)
                self.assertIn(name, available())
                self.assertEqual(LR[alias].name, alias)
                self.assertEqual(LR[alias].blocks, LR[name].blocks)

    def test_legacy_directory_and_exact_precedence(self):
        base = Path('old')
        old = base/'LR10.schem'
        new = base/'LR-循环触发-双循环衔接.schem'
        with patch.object(Path, 'is_file', lambda p: p == old):
            self.assertEqual(_resolve(base, new.stem), old)
        with patch.object(Path, 'is_file', lambda p: True):
            self.assertEqual(_resolve(base, new.stem), new)
            self.assertEqual(_resolve(base, old.stem), old)

    def test_loop_filter(self):
        w, lever = loop_pair()
        self.assertEqual(lever, (1, 0, 3))
        self.assertIn('powered=false', w[lever])
        self.assertNotIn((8, 0, 4), w)
        self.assertIn('copper_bulb', w[8, 0, 5])
        self.assertIn('comparator[facing=west', w[9, 0, 5])
        self.assertIn('observer[facing=north', w[9, 0, 6])
        self.assertEqual(w[9, 0, 7], 'minecraft:light_gray_wool')
        for name, x in [('LR-Loop-11gt', 4), ('LR-Loop-14gt', 2)]:
            b = get(name).blocks
            z = 6 if x == 4 else 5
            self.assertIn('observer[facing=south', b[x, 0, z])
            self.assertEqual(b[x, 0, z+1], 'minecraft:red_wool')
            self.assertEqual(b[x, 0, z-1], 'minecraft:white_wool')

    def test_scheduler(self):
        b = get('LR-2jz').blocks
        for x in range(10, 1, -2):
            self.assertIn('copper_bulb', b[x, 0, 5])
            if x > 2:
                self.assertIn('comparator[facing=east', b[x-1, 0, 5])
        b = get('成品2').blocks
        self.assertIn('comparator[facing=south', b[21, 2, 7])
        self.assertIn('comparator[facing=east', b[20, 2, 6])
        self.assertIn('copper_bulb', b[19, 2, 6])
        self.assertEqual(b[19, 2, 5], 'minecraft:smooth_stone')


if __name__ == '__main__':
    unittest.main()
