import unittest
from collections import Counter
from miaunoteblock.fractal.logic.fork_sustain import paired_runs,fork_cell,recenter
from miaunoteblock.fractal.logic.loop_schedule import event_count,execution_groups
from miaunoteblock.fractal.logic.shared_delay import bridges
from miaunoteblock.fractal.logic.physical import _rep,_support,_note,STONE


class ForkSustainTests(unittest.TestCase):
    def test_intersection_keeps_copy_rank_and_unequal_tails(self):
        attacks = Counter()
        for start,n in [(0,11),(16,8)]:
            for t in range(start,start+n):
                attacks[t,(6,38)] += 2
                attacks[t,(6,44)] += 1
        choices = list(paired_runs(attacks))
        self.assertIn(((((6,38),1),((6,44),0)),(0,16),8),choices)
        self.assertIn(((((6,38),0),((6,38),1)),(0,),11),choices)
        self.assertFalse(any(n>8 for pair,times,n in choices if len(times)>1))

    def test_two_pulses_and_lock_clearance(self):
        tones = [(6,40),(6,41)]
        w,ps,lead = fork_cell(tones,8,16)
        self.assertEqual(lead,5)
        self.assertEqual([len(phase) for phase in ps],[2,2])
        self.assertEqual(sum('observer[' in s for s in w.values()),2)
        self.assertTrue(all('facing=west' in s for s in w.values() if 'observer[' in s))
        self.assertTrue(all((x,y+1,z) not in w for phase in ps for x,y,z in phase))
        for gap in (13,18):
            with self.assertRaises(ValueError):
                fork_cell(tones,8,gap)
        with self.assertRaises(ValueError):
            fork_cell(tones,9,16)

    def test_mixed_loop_events_and_legacy_layout(self):
        old = dict(boxes=7,calls=[0,64,128,192],loop_sites=4,loop_strikes=24)
        self.assertEqual(event_count(old),204)
        new = dict(boxes=11,calls=old['calls'],loops=[
            dict(boxes=4,length=24,offsets=[0]),dict(boxes=4,length=8,offsets=[0,16])])
        self.assertEqual(event_count(new),332)
        self.assertEqual(list(execution_groups(new))[-1],(2,[0,2,4,6,16,18,20,22]))
        new['loops'][-1]['offsets'] = [0,12]
        with self.assertRaises(ValueError):
            event_count(new)

    def test_recenter_preserves_base_and_avoids_active_tap(self):
        w = {(1,1,0):_rep('west'),(-1,1,0):_rep('west'),(0,1,0):STONE}
        _note(w,(0,1,1),(6,40))
        sites = [[0,1,1,[0,64]]]
        by = {(0,1,1):(6,40)}
        w[0,0,0] = 'minecraft:waxed_copper_bulb'
        self.assertFalse(recenter(w,sites,by,1,(0,0,0)))
        del w[0,0,0]
        self.assertEqual(len(recenter(w,sites,by,1,(0,0,0))),1)
        self.assertEqual(sites,[[0,1,0,[0,64]]])
        self.assertEqual(w[0,0,0],'minecraft:clay')

    def test_share_parallel_wait_and_refuse_muted_note(self):
        calls = [0,64,128,192]
        w = {(2,1,4):STONE,(1,1,4):_rep('east')}
        for x in range(-7,2):
            w[x,0,0] = _rep('east',2 if x==-7 else 4)
        for x in range(3,42):
            w[x,1,4] = _rep('east',4)
        sites = []
        for p,t,i in [((2,1,3),176,3),((42,1,4),20,6),((-8,0,0),189,6)]:
            _note(w,p,(i,42))
            sites.append([*p,[t+u for u in calls]])
        _support(w)
        def options():
            return list(bridges(w,sites,dict(calls=calls),(0,0,0)))
        choice, = options()
        self.assertEqual((choice['blocks'],choice['repeaters']),(49,29))
        self.assertEqual(choice['arrival'],167)
        self.assertEqual(choice['moved'],(2,1,5))
        for pos in ((20,1,3),(-4,0,1),(10,2,4),(2,2,5)):
            with self.subTest(obstruction=pos):
                w[pos] = _rep('south')
                self.assertFalse(options())
                del w[pos]
        _note(w,(2,-2,5),(6,43))
        self.assertFalse(options())
        del w[2,-2,5]
        sites[1][-1].pop()
        self.assertFalse(options())
