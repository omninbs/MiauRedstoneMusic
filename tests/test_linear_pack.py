import unittest
from copy import deepcopy

from miaunoteblock.fractal.logic.edge_fold import GLASS
from miaunoteblock.fractal.logic.joint_layout import FRAMES
from miaunoteblock.fractal.logic.linear_pack import compact_linear
from miaunoteblock.fractal.logic.linear_tail import pack_tails, _layout
from miaunoteblock.fractal.logic.loop import _dust
from miaunoteblock.fractal.logic.physical import STONE, _note, _rep, _support
from miaunoteblock.fractal.render import world_bounds


def tails(counts, length=5):
    w = {(12, 3, -4): STONE, (12, 3, 20): STONE}
    meta = dict(sites=[], ear=(0, 0, 0), banks=[])
    for i, count in enumerate(counts):
        z = 4*i
        _note(w, (0, 0, z), (0, 44))
        meta['sites'].append([0, 0, z, [2, 41]])
        for x in range(1, length+1):
            w[x, 0, z] = _rep('west')
        for j, k in enumerate([z, z-1, z+1][:count]):
            _note(w, (length+1, 0, k), (3 if j == 0 else 1, 40+i))
            meta['sites'].append([length+1, 0, k, [2+length, 41+length]])
        meta['banks'].append(dict(stats=dict(layout='compact', notes=count+1, blocks=2*length+3+2*count)))
    return _support(w), meta


def stairs():
    w = {(8, -2, 8): STONE}
    for a, h in ((0, 0), (-1, 1), (-2, 2), (-1, 3), (0, 3)):
        w[a, h, 0] = _dust(east='side', west='side')
        w[a, h-1, 0] = GLASS
    w[1, 3, 0] = _rep('west')
    _note(w, (2, 3, 0), (3, 44))
    return _support(w), dict(ear=(0, 0, 0), sites=[[2, 3, 0, [7]]])


class LinearPackTests(unittest.TestCase):
    def test_common_drive_preserves_note_columns_and_bank_ownership(self):
        for counts in ([1, 3], [2, 3], [3, 3, 3, 2, 3]):
            with self.subTest(counts=counts):
                w, m = tails(counts)
                before = w.copy()
                edit, = pack_tails(w, m, world_bounds(w))
                n = sum(counts)
                self.assertEqual(edit['boxes'], n)
                self.assertEqual(edit['saved'], len(before)-len(w))
                self.assertEqual(edit['diodes'], (len(counts)-1)*5)
                self.assertEqual(sum('wire[' in s for s in w.values()), 0 if n <= 4 else n//2)
                self.assertEqual(m['banks'][edit['owner']]['stats']['notes'], n+1)
                self.assertEqual(len(m['sites']), len(counts)+n)
                for p, q in edit['moves']:
                    self.assertEqual(before[p], w[q])
                    x, y, z = q
                    self.assertNotIn((x, y+1, z), w)
                    if 'snare' in w[q]:
                        self.assertEqual(w[x, y-2, z], STONE)

    def test_rejects_partial_calls_cover_and_added_material(self):
        for reason in ('calls', 'cover', 'cost', 'source', 'radius'):
            w, m = tails([3, 3], 1 if reason == 'cost' else 5)
            if reason == 'calls':
                for s in m['sites'][4:]:
                    s[3][-1] += 1
            elif reason == 'cover':
                w[6, 1, 0] = STONE
            elif reason == 'source':
                m['sites'][0][3][-1] += 1
            elif reason == 'radius':
                m['ear'] = (-40, 0, 0)
            original = deepcopy((w, m))
            self.assertEqual(pack_tails(w, m, world_bounds(w)), [], reason)
            self.assertEqual((w, m), original)

    def test_dust_range(self):
        lead = dict(head=(0, 0, 0), step=-1)
        self.assertEqual(len(_layout(lead, 31)[1]), 31)
        self.assertIsNone(_layout(lead, 32))

    def test_live_base_and_non_linear_banks_are_untouched(self):
        w, m = tails([2, 2])
        for b in m['banks']:
            b['stats']['layout'] = 'loop'
        self.assertFalse(pack_tails(w, m, world_bounds(w)))
        del m['banks']
        w[6, -1, -1] = 'minecraft:piston[extended=false,facing=up]'
        self.assertFalse(pack_tails(w, m, world_bounds(w)))

    def test_fold_all_directions_and_support(self):
        for frame in FRAMES[::2]:
            w, m = stairs()
            w = {frame.to_world(p): frame.state(s, True) for p, s in w.items()}
            m['sites'][0][:3] = frame.to_world((2, 3, 0))
            edit, = compact_linear(w, m)
            self.assertEqual(edit['kind'], 'flat')
            self.assertEqual(world_bounds(w)['max'][1], 0)
            x, y, z, calls = m['sites'][0]
            self.assertEqual((y, calls), (0, [7]))
            self.assertEqual(w[x, y-2, z], STONE)
            self.assertNotIn((x, y+1, z), w)

    def test_collision_and_distance_leave_world_intact(self):
        for cause in ('collision', 'distance', 'covered'):
            w, m = stairs()
            if cause == 'collision':
                w[2, 0, 3] = STONE
            elif cause == 'distance':
                m['ear'] = (2, 0, -43)
            else:
                w[2, 1, 3] = STONE
            before = deepcopy((w, m))
            self.assertEqual(compact_linear(w, m), [])
            self.assertEqual((w, m), before)

    def test_neck_retimes_before_first_note(self):
        for shift in (1, 2):
            w = {(-2, -3, 5): STONE, (0, 0, 0): _rep('south'),
                 (-1, 0, 1): _rep('west', 4 if shift == 1 else 1),
                 (0, 0, 1): STONE, (0, 0, -1): STONE, (1, 0, -1): _rep('west')}
            _note(w, (2, 0, -1), (1, 45))
            m = dict(ear=(0, 0, 0), sites=[[2, 0, -1, [5]]])
            _support(w)
            edit, = compact_linear(w, m)
            self.assertEqual(edit['shift'], shift)
            self.assertEqual(m['sites'][0][2], shift-1)
            self.assertEqual(w[(1, 0, 0) if shift == 1 else (-1, 0, 1)], _rep('west', 2))
