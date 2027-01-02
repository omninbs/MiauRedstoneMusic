from collections import Counter
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parent))
from report_lr_iteration import counts, delta, metrics, table
from report_lr_exact import verify
from miaunoteblock.fractal.logic.compact_main import build_main
from miaunoteblock.fractal.logic.dense_score import compact_tracks
from miaunoteblock.fractal.logic.physical import _nb
from miaunoteblock.fractal.logic.phase_lr import trim_gray_leaf
from miaunoteblock.fractal.logic.joint_lr import expand


class ForkTests(unittest.TestCase):
    def test_all_overlapping_chord_starts_without_clock(self):
        def run(ticks):
            notes = Counter({(t,0,40):2 for t in ticks})
            notes.update((t,1,41) for t in ticks)
            notes[ticks[-1],0,40] -= 1
            return verify(notes)
        result = run([0,1,2,3,4])
        self.assertEqual(result,run([7,88,89,5001,5800]))
        self.assertEqual(result['distinct_repeats'],3)
        self.assertEqual(result['starts'],9)

    def test_shared_across_turns(self):
        for end in (110,230,310):
            score = Counter({(t,0,33):1 for t in range(0,end,8)})
            score[end,0,39] = 4
            opts = dict(tracks=compact_tracks(score),layer_pitch=3,tight_fan=True)
            base,_,_ = build_main(score,24,4,**opts)
            points = []
            w,_,info = build_main(score,24,4,sites=points,late_fork=True,**opts)
            self.assertLess(len(w),len(base))
            self.assertLess(info['fork_tick'],end-2)
            self.assertTrue(any(z>0 for x,y,z,ts in points))
            self.assertTrue(all((x,y+1,z) not in w for x,y,z,ts in points))
            self.assertEqual(Counter((t,w[x,y,z]) for x,y,z,(t,) in points),
                             Counter((t,_nb((i,k))) for t,i,k in score.elements()))

    def test_no_legal_fork(self):
        body = Counter({(0,0,40):4})
        with self.assertRaisesRegex(ValueError,'no clear inner note'):
            build_main(body,24,tracks=compact_tracks(body),late_fork=True)

    def test_gray_leaf(self):
        try:
            import highspy
        except ImportError:
            self.skipTest('optional HiGHS')
        group = [(Counter({(0,0,33):1}),list(range(0,512,64))),
                 (Counter({(0,0,34):1}),[0,64,128,192]),
                 (Counter({(0,0,35):5,(100,0,35):4}),[0,64]),
                 (Counter({(200,0,36):1}),[0])]
        score = expand(group)
        updated,limit = next(trim_gray_leaf(score,group))
        self.assertEqual(limit,{2:75})
        self.assertEqual(expand(updated),score)
        self.assertEqual(updated[2][0][100,0,35],3)


class IterationTests(unittest.TestCase):
    def row(self,x,n):
        return dict(size=[x,2,1],volume=2*x,blocks=n,air=2*x-n,passed=True,
                    source_events=3,ticks=2,tempo=10,folded_events=0,radius_at_ear=1,
                    materials=dict(note_block=1,repeater=1,stone=n-2))

    def test_ratio_and_deltas(self):
        a = {'first':self.row(4,4),'second':self.row(6,2)}
        b = dict(a,first=self.row(3,3))
        result = {(s,k):v for s,k,*v in table(a,b)}
        self.assertEqual(result['first','X'],[4,3,-1,-25])
        self.assertEqual(result['合计','空气除以非空气'][0],14/6)
        self.assertEqual(result['合计','空气除以非空气'][1],13/5)
        self.assertEqual(delta(0,7),(7,None))
        self.assertEqual(delta(None,7),(None,None))
        self.assertIsNone(dict(metrics({}))['合计']['空气除以非空气'])

    def test_reject_incomplete_and_inconsistent(self):
        with self.assertRaises(ValueError):
            counts(dict(self.row(3,3),air=1))
        rows = {'x':self.row(3,3)}
        with self.assertRaises(ValueError):
            list(table(rows,{'x':dict(rows['x'],passed=False)}))
        with self.assertRaises(ValueError):
            list(table(rows,{'x':dict(rows['x'],ticks=7)}))
