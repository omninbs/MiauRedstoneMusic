import unittest
from collections import Counter
from miaunoteblock.fractal.logic.lr_insert import insert
from miaunoteblock.fractal.logic.physical import _note, _rep


class InsertTests(unittest.TestCase):
    def fixture(self):
        w = {}
        _note(w, (4, 0, 0), (0, 40))
        return w, [[4, 0, 0, [1, 129], (0, 40)]], [], []

    def test_chain(self):
        args = self.fixture()
        w, sites, bulbs, joins = args
        cols = {t: Counter({(1, 42): 1}) for t in (2, 3, 8)}
        insert(*args, cols, 128, 0, 256)
        self.assertEqual(bulbs, [[4, 0, -1, [1, 129]]])
        self.assertEqual(joins, [(6, 2), (8, 3), (11, 8)])
        self.assertEqual(w[9, 0, -1], _rep('west', 4))
        self.assertEqual(w[10, 0, -1], _rep('west'))
        self.assertTrue(all(z in (-1, 0) for _, _, z in w))
        self.assertEqual(sum(c.total() for c in cols.values()), 3)

    def test_no_turn_or_centre_collision(self):
        for obstacle in ('turn', 'centre', 'side'):
            args = self.fixture()
            gap = 40 if obstacle == 'turn' else 128
            if obstacle != 'turn':
                _note(args[0], (6, 0, 0 if obstacle == 'centre' else -1), (0, 42))
            before = args[0].copy()
            insert(*args, {2: Counter({(1, 42): 1})}, gap, 0, 256)
            self.assertEqual(before, args[0])
            self.assertFalse(args[2])

    def test_only_positive_difference(self):
        args = self.fixture()
        cols = {t: Counter({(1, 42): 1}) for t in (2, 130, 131)}
        insert(*args, cols, 128, 0, 256)
        self.assertFalse(args[2])

    def test_spread_delay(self):
        args = self.fixture()
        _note(args[0], (7, 0, 0), (0, 49))
        insert(*args, {4: Counter({(1, 42): 1})}, 128, 0, 256)
        self.assertEqual(args[3], [(8, 4)])
        for x in (6, 7): self.assertEqual(args[0][x, 0, -1], _rep('west'))
