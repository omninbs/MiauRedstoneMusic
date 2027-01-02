import unittest
from collections import Counter
from random import Random

from miaunoteblock.fractal.logic.chord_loop import chord_loop, add_cover
from miaunoteblock.fractal.logic.sustain_reuse import proposals, runs
from miaunoteblock.fractal.logic.physical import _note, _rep, _support


class SharedLoopTests(unittest.TestCase):
    def test_copy_partition(self):
        rng = Random(2)
        for _ in range(20):
            score = Counter((rng.randrange(20),(6,rng.randrange(40,42))) for _ in range(140))
            copies = [(t,tone,rank) for (start,length),parts in runs(score).items()
                      for tone,rank in parts for t in range(start,start+length)]
            self.assertEqual(len(copies),len(set(copies)))
            self.assertEqual(Counter((t,tone) for t,tone,_ in copies),score)

    def test_layout_and_stop_budget(self):
        for n in (1,2,3,4,7):
            for length in range(5,66,1 if n<=2 else 2):
                w,phases,lead = chord_loop([(6,40)]*n,length)
                self.assertEqual(lead,int(n<=2))
                self.assertEqual(len(set(phases[0]+phases[1])),2*n)
                for x,y,z in phases[0]+phases[1]:
                    self.assertNotIn((x,y+1,z),w)
                    self.assertIn('clay',w[x,y-1,z])
                delays = [int(s.split('delay=')[1][0]) for s in w.values() if 'repeater[' in s]
                self.assertEqual(sum(delays),2+lead+length)
                self.assertTrue(all(1<=v<=4 for v in delays))

    def test_shutter_clearance_and_limits(self):
        w,phases,_ = chord_loop([(6,38),(6,40)],31)
        p = phases[0][1]
        before = w[p]
        self.assertEqual(add_cover(w,p),(p[0],4,p[2]))
        self.assertEqual(before,w[p])
        with self.assertRaises(ValueError):
            add_cover(w,p)
        for n,length in ((0,11),(3,10),(2,4),(27,11)):
            with self.assertRaises(ValueError):
                chord_loop([(6,40)]*n,length)

    def test_placement_preserves_unison_and_checks_calls(self):
        world,sites,tones = {},[],{}
        calls = [0,70,140,210]
        def note(x,z,t,tone):
            _note(world,(x,4,z),tone)
            tones[x,4,z] = tone
            sites.append([x,4,z,[u+t for u in calls]])
        for x in range(-1,54,2):
            world[x,4,0] = _rep('east')
        note(52,0,5,(6,37))
        for t in range(10,34):
            x = 2*(33-t)
            note(x,0,t,(6,43))
            note(x,1,t,(6,48))
        note(0,-1,33,(6,48))
        _support(world)
        def options(ear):
            return list(proposals(world,sites,calls,tones,ear))
        before = world.copy()
        choices = options((26,4,0))
        self.assertEqual({c['saved_boxes'] for c in choices},{22,44})
        self.assertEqual(max(c['saved_boxes'] for c in choices),44)
        for c in choices:
            self.assertEqual(c['saved_boxes'],22*len(c['tones']))
            self.assertGreater(c['saved_blocks'],0)
            self.assertEqual(sum(len(s[3]) for s in c['new_sites']),96*len(c['tones']))
            self.assertEqual(len(c['remove_sites']),24*len(c['tones']))
            merged = {p:v for p,v in world.items() if p not in c['delete']}
            merged.update(c['add'])
            self.assertEqual(len(merged)+c['saved_blocks'],len(world))
        self.assertEqual(world,before)
        self.assertFalse(options((-10,4,0)))
        sites[0][3].pop()
        self.assertFalse(options((26,4,0)))
