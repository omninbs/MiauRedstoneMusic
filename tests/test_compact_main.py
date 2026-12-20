import unittest
from collections import Counter
from math import prod
import re

from miaunoteblock.fractal.logic.reference_main import build_main
from miaunoteblock.fractal.logic.copper_song import _nb, _base


class CompactMain(unittest.TestCase):
    def test_default_and_validation(self):
        events = Counter({(0,0,33):3,(120,1,39):1})
        self.assertEqual(build_main(events,32),build_main(events,32,layout='conveyor'))
        self.assertEqual(build_main({},16,layout='compact')[2]['notes'],0)
        for kwargs in (dict(width=7),dict(width=8,lead=2),dict(width=8,layout='unknown')):
            with self.assertRaises(ValueError):
                build_main(events,**dict({'layout':'compact'},**kwargs))

    def test_snapshots_and_support(self):
        events = Counter((t,i,37+i) for t in range(0,450,7) for i in range(10))
        events[12,3,44] = 4
        for width in (8,9,24,39,48):
            points=[]
            w,lead,stats=build_main(events,width,20,sites=points,layout='compact')
            self.assertEqual(lead,20)
            self.assertEqual(stats['volume'],prod(stats['size']))
            self.assertEqual(stats['blocks'],len(w))
            self.assertGreater(stats['compact_turns'],0)
            self.assertGreater(stats['risers'],0)
            self.assertEqual(stats['notes'],len(points))
            self.assertEqual(Counter((t,_nb((i,k)),_base((i,k))) for (t,i,k),n in events.items() for _ in range(n)),
                             Counter((t,w[x,y,z],w[x,y-1,z]) for x,y,z,(t,) in points))
            for (x,y,z),s in w.items():
                if 'note_block[' in s:
                    self.assertNotIn((x,y+1,z),w)
                if 'repeater[' in s or 'wire[' in s:
                    self.assertIn((x,y-1,z),w)
                if 'repeater[' in s:
                    facing=re.search('facing=(\\w+)',s)[1]
                    dx,dz={'west':(-1,0),'east':(1,0),'north':(0,-1),'south':(0,1)}[facing]
                    self.assertIn((x+dx,y,z+dz),w)

    def test_turn_delay(self):
        # Four three-slot columns fill one row. The next chord sinks in
        # the turn, triggering both notes after one transverse diode.
        events=Counter({(t,0,40):3 for t in range(4)})
        events[6,1,44]=2
        sites=[]
        w,_,stats=build_main(events,8,3,layout='compact',sites=sites)
        self.assertEqual(stats['compact_sinks'],1)
        self.assertIn('delay=3',w[9,0,-6])
        self.assertEqual([p[:3] for p in sites if p[3]==[6]],[[9,0,-7],[9,0,-8]])
