import unittest
from collections import Counter, defaultdict
from types import SimpleNamespace
from miaunoteblock.fractal.logic.hold_bank import joint_bank


class JointTests(unittest.TestCase):
    def bank(self, events):
        cols=defaultdict(Counter)
        raw=SimpleNamespace(notes=[])
        for t,i,k in events:
            cols[t][i,k]+=1
            raw.notes.append(SimpleNamespace(tick=t,instrument=i,key=k))
        sites=[]
        loops=joint_bank(raw,cols,{},sites,[],20)
        self.assertEqual(Counter(t for t,i,k in events),
                         Counter(t for x,y,z,ts in sites for t in ts)+
                         Counter({t:sum(row.values()) for t,row in cols.items()}))
        self.assertTrue(all(n>=0 for row in cols.values() for n in row.values()))
        return loops,cols

    def test_order_and_duplicates(self):
        loops,cols=self.bank([(t,1,42) for t in range(32)]+[(3,1,42)]+
                             [(40+t*4,3,55) for t in range(12)])
        self.assertEqual([r['period'] for r in loops],[1,4])
        self.assertEqual(cols[3][1,42],1)
        self.assertEqual(cols[31][1,42],1)

    def test_late(self):
        loops,_=self.bank([(861+t,3,57) for t in range(25)])
        self.assertEqual(loops[0]['start'],861)

    def test_long_and_unison(self):
        loops,_=self.bank([(t,1,42) for t in range(126)]*2)
        self.assertEqual(sorted(r['start'] for r in loops),[0,0,63,63])
        self.assertTrue(all(r['length']==63 for r in loops))

    def test_compact_late_clock(self):
        import re
        cols=defaultdict(Counter)
        notes=[]
        for t in range(861,886):
            cols[t][3,57]+=1
            notes.append(SimpleNamespace(tick=t,instrument=3,key=57))
        w={};bulbs=[]
        loop,=joint_bank(SimpleNamespace(notes=notes),cols,w,[],bulbs,20)
        self.assertEqual(loop['z'],-8)
        self.assertGreaterEqual(min(z for x,y,z in w),-20)
        # Negative fan starts at rt 6. Include all switchbacks through the
        # last tap, but not the lock or feedback diodes south of the bulb.
        delay=sum(int(re.search('delay=(.)',s)[1]) for (x,y,z),s in w.items()
                  if 'repeater' in s and (x==0 or z<=loop['z']))
        self.assertEqual(6+delay-20,bulbs[0][3][0])
        self.assertEqual(bulbs[0][3][0]+3,861)

    def test_period_channels(self):
        for step in (2,4,6,8):
            loops,_=self.bank([(32+t*step,1,44) for t in range(10)])
            self.assertEqual(loops[0]['period'],step)
        loops,_=self.bank([(32+t*4,t%2,44) for t in range(10)])
        self.assertFalse(loops)
