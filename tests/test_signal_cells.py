import unittest
from miaunoteblock.fractal.logic.hold_bank import oscillator
from miaunoteblock.fractal.logic.loop import loop_blocks, loop_for_length
from miaunoteblock.fractal.logic.signal_cells import folded_transmission, comparator_decay
from miaunoteblock.fractal.logic.templates import get


class SignalCells(unittest.TestCase):
    def test_examples(self):
        for name, result in [('信号传输-折叠结构-宽2', folded_transmission(6, stages=3)),
                             ('延迟器-比较器的红石信号延迟递减', comparator_decay())]:
            w, data = result
            expected = {(x-1,0,z-1): s for (x,y,z),s in get('LR-'+name).blocks.items()
                        if y==1 and x in (1,2) and z>=2}
            def state(s):
                block, props = s[:-1].split('[')
                return block, sorted(props.split(','))
            self.assertEqual({p:state(s) for p,s in expected.items()},
                             {p:state(s) for p,s in w.items() if p[1]==0})
            for x,y,z in expected:
                self.assertIn((x,y-1,z),w)
            self.assertNotIn(data['input'],w)
            self.assertNotIn(data['output'],w)

    def test_fold_budget(self):
        for d in range(2,257):
            w,data=folded_transmission(d)
            delays=[int(s.split('delay=')[1][0]) for s in w.values() if 'repeater' in s]
            self.assertEqual(sum(delays),d)
            self.assertEqual(max(delays),data['pulse_floor_rt'])
            self.assertTrue(all(1<=n<=4 for n in delays))
        for d in (-1,0,1,1.5):
            with self.assertRaises(ValueError): folded_transmission(d)

    def test_decay_budget(self):
        for n in (1,4,12):
            w,data=comparator_decay(n)
            self.assertEqual(data['lap_rt'],sum('comparator' in s for s in w.values()))
            self.assertEqual(data['loss_per_lap'],2)
        with self.assertRaises(ValueError): comparator_decay(0)

    def test_loop_dust(self):
        w={};oscillator(w,0,0,(0,33),31)
        for name,x,z in [('奇',4,4),('偶',2,3)]:
            ref=get('LR-循环触发-'+name+'数时长').blocks
            for dx in (-1,0):
                self.assertEqual(w[dx,0,5],ref[x+dx,0,z].replace('north=side','north=none').replace('south=none','south=side') if dx==0 else ref[x+dx,0,z])
        for n,x,z in [(10,2,2),(13,1,3)]:
            cell,_=loop_blocks(loop_for_length(n))
            self.assertIn('east=none',cell[x,0,z])
            self.assertIn('west=side',cell[x,0,z])
            self.assertIn((x-1,-1,z),cell)
