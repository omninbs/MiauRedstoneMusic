import unittest
from miaunoteblock.fractal.logic.fork_cell import cell
from miaunoteblock.fractal.logic.physical import _note, _rep, _support, LEVER, STONE
from simulators.redstone_sim.blocks import parse_block
from simulators.redstone_sim.simulator import Simulator


class ForkCellTests(unittest.TestCase):
    def test_chain(self):
        for pulse in (2, 3, 4):
            with self.subTest(pulse=pulse):
                lever = (-2, 0, 0)
                w = {lever: LEVER, (-1, 0, 0): _rep('west', pulse)}
                expected = []
                for j in range(3):
                    local, m = cell((1, 35+j), (3, 39+j))
                    origin = j * 8
                    for (x,y,z), block in local.items():
                        p = (origin+x,y,z)
                        self.assertNotIn(p, w)
                        w[p] = block
                    w[origin+5,0,0] = _rep('west')
                    _note(w, (origin+6,0,0), (1, 48))
                    if j < 2:
                        w[origin+7,0,0] = _rep('west')
                    for i in range(4):
                        start = pulse + i*32 + j*12
                        expected.append((2*(start+7), (origin+4,0,3 if i%2 else -4), (6 if i%2 else 2)+j))
                        expected.append((2*(start+11), (origin+6,0,0), 15))
                inputs = {t: {lever: t%64 == 0} for t in range(256)}
                sim = Simulator({p: parse_block(b) for p,b in _support(w).items()})
                r = sim.run([], max_ticks=300, tick_inputs=inputs)
                self.assertEqual([(e['game_tick'],e['pos'],e['pitch']) for e in r['events']], sorted(expected))
                self.assertEqual(r['final_bulbs'], {(8*j+1,0,0):False for j in range(3)})
                self.assertFalse(any(r['final_repeaters'].values()))
                self.assertFalse(any(r['final_comparators'].values()))

    def test_geometry(self):
        w,m = cell((3, 33), (1, 57))
        self.assertEqual(m, dict(width=4,delay=10,a_rt=7,b_rt=7,a_pos=(4,0,-4),
                                 b_pos=(4,0,3),bulb=(1,0,0),bulb_rt=0))
        self.assertEqual(w[0,0,0], STONE)
        self.assertEqual(w[m['width'],0,0], STONE)
        for (x,y,z), block in w.items():
            self.assertTrue(0 <= x <= 4 and -4 <= z <= 3)
            if 'note_block' in block:
                self.assertNotIn((x,y+1,z), w)
            if 'repeater' in block or 'comparator' in block:
                self.assertIn((x,y-1,z), w)
