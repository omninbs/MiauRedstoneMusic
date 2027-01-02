"""Offline fixtures for the late finite divider; no server is started."""
import unittest
from miaunoteblock.fractal.logic import lr_clock, region_bus
from miaunoteblock.fractal.logic.physical import STONE, _support
from miaunoteblock.fractal.logic.quarter_clock import quarter_feed
from miaunoteblock.fractal.logic.long_score import _shared_delay, _split_ramp
from miaunoteblock.fractal.logic.tree_select import X, _divider


def delay(s):
    return int(s.split('delay=')[1][0])


class ClockTests(unittest.TestCase):
    def test_tail_samples(self):
        for first in (561,1497,1529,1023,563,1146,1562):
            old, w = {}, {(0,0,0):STONE}
            region_bus.trunk(old, first)
            bus = lr_clock.trunk(w, first)
            self.assertLess(len(_support(w)), len(_support(old)))
            region_bus.tap(w,bus,14,first)
            self.assertEqual(bus['root_tick'], first-10)
            self.assertEqual(bus['taps'][0]['first'], first)
            self.assertEqual(set(p for p,s in w.items() if 'bulb' in s),
                             {(x,y,z) for x,y,z,_ in bus['bulb_edges']})
            count = bus['clock_count']
            self.assertEqual(len(bus['bulb_edges']),count.bit_length())
            for x,y,z,edges in bus['bulb_edges']:
                lit = 'lit=true' in w[x,y,z]
                initial = lit
                for run in (0,1):
                    for _, state in edges:
                        lit = not lit
                        self.assertEqual(lit, state ^ bool(run*len(edges)%2))
                self.assertEqual(lit,initial)
                self.assertFalse(initial)
                self.assertTrue(edges)
                self.assertFalse(edges[-1][1])
            output_delay=sum(delay(s) for (u,v,q),s in w.items() if 'repeater' in s and
                             (u==15 and 18<q<30 and q!=24 or u>=1 and 16<=q<=18))
            self.assertEqual(38+output_delay+(count-1)*bus['clock_period'],first)

    def test_budget(self):
        for first in range(400,2000):
            m=lr_clock.trunk({},first)
            self.assertGreater(m['clock_count'],1)

    def test_short(self):
        a,b={},{}
        self.assertFalse(lr_clock.trunk(a,200)['bulb_edges'])
        region_bus.trunk(b,200)
        self.assertEqual(a,b)

    def test_all_fine_settings_and_overflow(self):
        for first in range(400,4761):
            bits,period,fine=lr_clock._plan(first)
            self.assertTrue(43<=period<=150 and 0<=fine<=54)
            self.assertEqual(first,56+((1<<bits)-1)*period+fine)
        self.assertIsNone(lr_clock._plan(4761))
        for shift in (0,8,32):
            w,edges={},[]
            with self.assertRaises(ValueError):
                _divider(w,4761-17+2*shift,0,edges,shift)
            self.assertFalse(w or edges)
        for fine in range(55):
            w={}
            data=lr_clock.trunk(w,4706+fine,compact_output=True)
            self.assertEqual(data['fine_rt'],fine)
            self.assertEqual(data['fold_repeaters'],sum('repeater[' in s for s in w.values()))
            self.assertEqual(18+fine,sum(delay(s) for (x,y,z),s in w.items()
                if 'repeater[' in s and (x==15 and 18<z<30 and z!=24 or x>=1 and 16<=z<=18)))

    def test_direct_drive_and_feedback_budgets(self):
        for period in range(43,151):
            w={}
            lr_clock.trunk(w,0,pulse_train=(5,period))
            def rt(row):
                return sum(delay(s) for (x,y,z),s in w.items() if 'repeater[' in s and row(x,z))
            self.assertEqual(rt(lambda x,z:z==30 and 3<=x<=12),11)
            self.assertEqual(rt(lambda x,z:z==32 and 3<=x<=14),13)
            self.assertEqual(rt(lambda x,z:z>=24 and (x>=16 or z==24 and x>=3)),period-19)
            self.assertEqual(sum('repeater[' in s for (x,y,z),s in w.items()
                                 if 3<=x<=14 and z in (30,32)),8)
            if period==64:
                self.assertEqual(sum('repeater[' in s for (x,y,z),s in w.items()
                                     if x>=16 or z==24 and x>=3),12)

    def test_quarter_tap_preserves_return_and_approach(self):
        for turn,period in ((18,80),(21,96),(22,101),(24,150)):
            shift=turn-X
            a=turn+11
            width=turn+8
            fixed=shift+28
            w={}
            main=_divider(w,39+2*shift+31*period+21,5,[],shift)
            self.assertEqual(main['period'],period)
            def budget(world,path):
                return sum(delay(world[p]) for p in path if 'repeater[' in world[p])
            before=[(x,0,10) for x in range(a-3,a+5)]
            after=[(x,0,12) for x in range(a-2,a+4)]+[(x,0,11) for x in (a-3,a+4)]
            approach=[(x,0,10) for x in range(X+1,turn+1)]
            trim=[(x,2,9) for x in range(-4,a-7)]
            for fine in range(width//2+1,4*width+1):
                layout=w.copy()
                tap=quarter_feed(layout,main,turn,fixed+8*period+fine)
                self.assertEqual(budget(layout,after),budget(w,before))
                self.assertEqual(budget(layout,approach),shift)
                self.assertEqual(budget(layout,trim),fine)
                self.assertEqual(tap['trim_cells'],sum('repeater[' in layout[p] for p in trim))
                self.assertEqual(tap['readers'],[[-a,0,9],[-a-2,0,9]])
                for x,y,z in tap['readers']:
                    self.assertIn('comparator[',layout[-x,y,z])
                    self.assertIn('bulb[',layout[-x,y,z-1])
                if turn==22 and fine==86:
                    self.assertEqual((main['delay'],tap['delay'],tap['trim_cells']),(3255,954,22))

    def test_quarter_tap_rejections_leave_divider_intact(self):
        w={}
        main=_divider(w,3255,5,[],shift=32)
        for world,clock,ticks in ((w,main,883),(w,main,989),(w,dict(main,cycles=16),954),
                                  ({},main,954),({**w,(33,0,9):STONE},main,954),
                                  ({**w,(X+3,0,10):STONE},main,954)):
            saved=world.copy()
            with self.assertRaises(ValueError):
                quarter_feed(world,clock,22,ticks)
            self.assertEqual(world,saved)

    def test_shared_trim_follows_both_absolute_arrivals(self):
        for height in (25,26):
            self.check_shared_trim(height)

    def check_shared_trim(self,height):
        for first in (3236,3252,3280,3300):
            w={}
            ticks,route=_shared_delay(w,22,3336,first,21,height)
            fork=-route['fork_probe'][0]-1
            at=5+ticks-(22-X)+5+22-fork-1
            self.assertEqual(at+sum(delay(w[x,0,12]) for x in range(X+1,fork)),3336-14)
            upper=sum(delay(s) for (x,y,z),s in w.items() if y>0 and 'repeater[' in s)
            self.assertEqual(at+upper+9,first+21)
            self.assertEqual(route['upper_rt'],upper)
        for first in (2100,3600):
            w={}
            with self.assertRaises(ValueError):
                _shared_delay(w,22,3336,first,21,height)
            self.assertEqual(w,{})

    def test_two_decks_share_one_stair(self):
        w={}
        _split_ramp(w,40)
        self.assertEqual({z for _,_,z in w},{40})
        self.assertEqual(delay(w[-3,8,40])-delay(w[-3,4,40]),2)
        self.assertEqual(sum('repeater[' in s for s in w.values()),5)
