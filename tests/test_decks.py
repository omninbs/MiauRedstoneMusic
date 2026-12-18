import unittest
import re
from miaunoteblock.fractal.logic.decks import folded_link, topology


class DeckTests(unittest.TestCase):
    def test_exact_delay(self):
        for u in (13,24,46):
            for delay in (120,383,890,1016,1355):
                world={}
                n=folded_link(world,u,26,delay)
                ds=[int(re.search('delay=(.)',s)[1]) for s in world.values() if 'repeater' in s]
                self.assertEqual(len(ds),n)
                self.assertEqual(sum(ds),delay)
                self.assertTrue(all(1<=d<=4 for d in ds))

    def test_impossible_delay(self):
        with self.assertRaisesRegex(ValueError,'link delay'):
            folded_link({},30,26,2)

    def test_common_regions(self):
        for kind,ticks in [('front',[30]),('rear',[4]),('middle',[4,30])]:
            self.assertEqual(topology([(0,0,0,[t,t+64],None) for t in ticks],[20]),kind)
        sites=[(0,0,0,[t,t+64],None) for t in (4,30,50)]
        self.assertEqual(topology(sites,[20,40]),'multiple_middle')
        self.assertEqual(topology(sites[::2],[20,40]),'adjacent')
