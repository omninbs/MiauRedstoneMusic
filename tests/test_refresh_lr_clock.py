import unittest

from miaunoteblock.fractal.logic.lr_clock import trunk
from miaunoteblock.fractal.logic.physical import STONE, _rep
from refresh_lr_clock import refresh


class ClockRefreshTests(unittest.TestCase):
    def test_reemit_preserves_unrelated_wiring(self):
        local = {}
        trunk(local,0,pulse_train=(3,64))
        bank = dict(clock_cycles=8,clock_period=64,feedback=[[9,12,58]])
        routes = [dict(bank=bank),dict(bank={})]
        target = {(x-6,y+12,z+26):s for (x,y,z),s in local.items() if z>=24 and x>=-1}
        target[-99,0,0] = STONE
        world = target.copy()
        world[0,12,56] = _rep('west',3)
        edits = refresh(world,routes)
        self.assertEqual(set(edits),{(0,12,56)})
        self.assertEqual(world | edits,target)
        self.assertFalse(refresh(target,routes))
        world[0,12,56] = STONE
        with self.assertRaises(ValueError):
            refresh(world,routes)
        self.assertEqual(world[0,12,56],STONE)
