import unittest
from collections import Counter
from miaunoteblock.fractal.logic.reference_main import _allocate_loop, build_main
from miaunoteblock.fractal.logic.dense_main import build_main as dense


class ConveyorTests(unittest.TestCase):
    def test_allocations(self):
        for length in range(4,50,2):
            for delay in range(2*length-2,4*(3*length-4)+1):
                a,b,c = _allocate_loop(length,delay)
                self.assertEqual(delay,sum(a+b+c))
                self.assertTrue(all(1<=k<=4 for k in a[::2]+b+c[::2]))
                self.assertTrue(all(0<=k<=4 for k in a+c))

    def test_true_target_fold(self):
        notes = Counter({(110,0,39):3})
        sites=[]
        world,lead,meta=build_main(notes,48,4,sites=sites)
        self.assertEqual(lead,4)
        self.assertEqual(meta['conveyor_loops'],1)
        self.assertEqual(sum('target[' in b for b in world.values()),2)
        self.assertEqual(sum(int(b.split('delay=')[1][0]) for p,b in world.items()
                             if 'repeater[' in b and p[0]>0),112)
        self.assertEqual([r[3] for r in sites],[[110]]*3)
        self.assertLess(meta['volume'],dense(notes,48,4)[2]['volume'])

    def test_short_and_stacked(self):
        for notes in (Counter(),Counter({(t,0,35):6 for t in range(40)})):
            a,b=[],[]
            x,l,m=build_main(notes,12,12,sites=a)
            y,k,n=dense(notes,12,12,sites=b)
            self.assertEqual(a,b)
            self.assertEqual(x,y)
            self.assertEqual(l,k)
            self.assertEqual(m['triples'],n['triples'])
