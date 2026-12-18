"""Offline decoder: read the actual folded columns, not the packing plan."""
from collections import Counter
import re
import unittest

from miaunoteblock.fractal.logic.packed_main import build_main
from miaunoteblock.fractal.logic.physical import STONE, _base, _nb, _rep


class PackedMain(unittest.TestCase):
    def decode(self, score, width, fixed=None):
        world, lead, stats = build_main(score, width, fixed)
        self.assertEqual(world[0,0,0], STONE)
        self.assertEqual(world[0,0,-1], _rep('south'))
        self.assertEqual(world[0,0,-2], STONE)
        self.assertFalse(any(abs(z) <= 1 and x for x,y,z in world))
        if fixed is not None:
            self.assertEqual(lead, fixed)
        got = Counter()
        groups = Counter()
        for z in {z for x,y,z in world if x == 1 and y == 0}:
            delay = 0
            side = 1 if z > 0 else -1
            for u in range(side, z, 2*side):
                self.assertEqual(world[0,0,u], _rep('north' if side > 0 else 'south'))
                self.assertEqual(world[0,0,u+side], STONE)
                delay += 1
            for y in range(0, max(p[1] for p in world)+1, 4):
                step = -1 if y % 8 else 1
                for x in (range(1,width+1) if step == 1 else range(width,0,-1)):
                    state = world.get((x,y,z),'')
                    if 'repeater[' in state:
                        self.assertIn('facing=west' if step == 1 else 'facing=east', state)
                        delay += int(re.search(r'delay=(\d)',state)[1])
                    if 'note_block[' not in state:
                        continue
                    self.assertIn('repeater[', world[x-step,y,z])
                    size = 0
                    for v in (z,z-1,z+1):
                        block = world.get((x,y,v),'')
                        if 'note_block[' not in block:
                            continue
                        self.assertNotIn((x,y+1,v),world)
                        got[delay-lead,block,world[x,y-1,v]] += 1
                        size += 1
                    groups[size] += 1
        self.assertEqual(got,Counter((t,_nb((i,k)),_base((i,k)))
                                     for t,i,k in score.elements()))
        self.assertEqual(stats['triples'], groups[3])
        self.assertEqual(stats['notes'],score.total())
        self.assertEqual(stats['blocks'],len(world))
        return stats

    def test_partial_and_duplicate_chords(self):
        score = Counter({(0,0,40): 7, (1,1,39): 2, (20,3,33): 1})
        self.assertEqual(self.decode(score,12,10)['triples'],2)

    def test_turns_and_alternating_directions(self):
        score = Counter((t, i%16, 33+(t+i)%25) for t in range(98) for i in range(1+t%12))
        stats = self.decode(score, 13)
        self.assertGreater(stats['turns'], 5)
        self.assertLess(stats['radius'],46)

    def test_rest_and_empty(self):
        self.decode(Counter(),52,9)
        self.decode(Counter({(91,3,37):3}),12,2)

    def test_reject_short_lead(self):
        with self.assertRaisesRegex(ValueError,'isolation'):
            build_main(Counter({(0,0,33): 3}),52,1)
