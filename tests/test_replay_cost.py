from collections import Counter
from unittest import TestCase

from miaunoteblock.fractal.generators.dense import _omit_harp_glass
from miaunoteblock.fractal.logic.compact_main import build_main
from miaunoteblock.fractal.logic.dense_score import bands, delay_tracks
from miaunoteblock.fractal.logic.multi_lr import _fold_edges, _replay_kind, extract, place
from miaunoteblock.fractal.logic.physical import _note
from miaunoteblock.fractal.logic.replay_cost import capped_plan, economy_plans


def expand(group):
    result = Counter()
    for body, calls in group:
        for (tick, inst, key), n in body.items():
            for shift in calls:
                result[tick+shift, inst, key] += n
    return result


class MaterialTests(TestCase):
    def test_folded_banks_use_binary_edges_and_match_every_call(self):
        for count in (8,16):
            times = [16*i for i in range(count)]
            score = Counter({(t, 1, 39):2 for t in times})
            n, body, calls, rest = extract(score, count)
            self.assertEqual((n,calls,rest), (2,times,Counter()))
            self.assertEqual(_fold_edges(calls), [16,32,64,128][:count.bit_length()-1])
            world, m = place(score, [(body, calls)], 48, 0)
            self.assertEqual(m['routes'][0]['replay'], 'folded')
            self.assertEqual([s[3] for s in m['sites']], [times,times])
            self.assertEqual(sum('note_block[' in s for s in world.values()), 2)
            calls[-1] += 1
            self.assertEqual(_replay_kind(calls), 'taps')

    def test_peak_overflow_is_available_for_later_banks(self):
        calls = [[0,16,32,48],[0,16]]
        score = Counter({(t,1,40):7 for t in calls[0]})
        score[48,2,44] = 2
        group = capped_plan(score, calls, (1,1))
        self.assertEqual(expand(group),score)
        self.assertEqual(group[0][0].total(),3)
        # The middle attack still has one spare voice after the first pair.
        self.assertEqual(group[1][0],Counter({(0,1,40):3,(16,1,40):1,(32,1,40):3}))
        self.assertEqual(group[-1][0].total(),4)
        self.assertEqual(score[0,1,40],7)
        with self.assertRaises(ValueError):
            capped_plan(score,calls,(0,1))

    def test_search_never_drops_multiplicities(self):
        score = Counter({(t,1,40):8 for t in range(0,128,16)})
        seed = capped_plan(score, [[0,16,32,48]], (3,))
        trials = list(economy_plans(score,seed))
        self.assertGreater(len(trials),1)
        for (_, boxes),_,group in trials:
            self.assertEqual(expand(group),score)
            self.assertEqual(boxes,sum(body.total() for body,_ in group))

    def test_delay_packing_saves_physical_repeaters(self):
        score = Counter({(t,1,40):1 for t in range(96)})
        score[0,1,40] = 12
        def build(tracks):
            points = []
            w,_,_ = build_main(score,48,tracks=tracks,layer_pitch=3,
                               sites=points,tight_fan=True)
            self.assertEqual(Counter(t for *_,ts in points for t in ts),
                             Counter(t for t,_,_ in score.elements()))
            return sum('repeater[' in s for s in w.values())
        self.assertLess(build(delay_tracks(score)), build(bands(score,16)))

    def test_harp_cleanup_preserves_other_glass_and_sand_support(self):
        w = {}
        for x,i in enumerate((0,4,3)):
            _note(w,(x,0,0),(i,40))
        w[3,-1,0] = 'minecraft:glass'
        before = w.copy()
        self.assertEqual(_omit_harp_glass(w),1)
        del before[0,-1,0]
        self.assertEqual(w,before)
        self.assertEqual(_omit_harp_glass(w),0)
