from collections import Counter
from unittest import TestCase
from unittest.mock import patch

from miaunoteblock.fractal.logic.placement import candidates, ear_radius, placement_rank, translate
from miaunoteblock.fractal.logic.multi_lr import compile_multi, place


class PlacementTests(TestCase):
    def test_translation_preserves_local_event_schedule(self):
        world={(0,0,0):'minecraft:note_block[instrument=harp,note=0,powered=false]'}
        sites=[(0,0,0,[0,10])]
        moved,points=translate(world,sites,(7,3,-4))
        self.assertIn((7,3,-4),moved)
        self.assertEqual(points,[(7,3,-4,[0,10])])
        self.assertEqual(ear_radius(points)[1],0)

    def test_radius_measured_from_actual_note_sites(self):
        ear,radius=ear_radius([(0,0,0,[0]),(6,0,0,[1])])
        self.assertEqual(ear,(3,0,0))
        self.assertEqual(radius,3)

    def test_place_preserves_events_and_note_top_clearance_with_small_pad(self):
        score = Counter({(8,0,40):1,(16,1,42):1,(24,2,44):1})
        world, meta = place(score, [(score,[0])], 40, clearance_pad=2)
        restored = Counter()
        for x,y,z,times in meta['sites']:
            state = world[x,y,z]
            self.assertTrue(state.startswith('minecraft:note_block'))
            self.assertNotIn((x,y+1,z), world)
            for tick in times:
                restored[tick,state] += 1
        expected = Counter()
        for (tick,instrument,key), count in score.items():
            from miaunoteblock.fractal.logic.copper_song import _nb
            expected[tick,_nb((instrument,key))] += count
        self.assertEqual(restored, expected)

    def test_yz_2x2_rigid_pack_beats_serial_and_preserves_events(self):
        note = 'minecraft:note_block[instrument=harp,note=0,powered=false]'
        worlds = []
        sites = []
        expected = Counter()
        for i in range(4):
            world = {(0,0,0):note, (0,-1,0):'minecraft:stone',
                     (1,0,0):'minecraft:smooth_stone', (2,0,0):'minecraft:smooth_stone',
                     (0,0,1):'minecraft:smooth_stone', (0,0,2):'minecraft:smooth_stone'}
            times = [i*10, i*10+4]
            worlds.append(world)
            sites.append([(0,0,0,times)])
            expected.update(times)

        layouts = list(candidates(worlds, sites, step=8, layer_gap=1))
        serial = min((c for c in layouts if c['kind'] == 'z_serial'), key=placement_rank)
        stacked = min((c for c in layouts if c['kind'] == 'yz_2x2'), key=placement_rank)

        self.assertLess(stacked['radius'], serial['radius'])
        restored = Counter(t for _x,_y,_z,times in stacked['sites'] for t in times)
        self.assertEqual(restored, expected)
        for x,y,z,_times in stacked['sites']:
            self.assertNotIn((x,y+1,z), stacked['world'])

    def test_real_compile_multi_three_modules_beats_serial_and_is_exact(self):
        modules = []
        score = Counter()
        for tick, instrument, key in ((8,0,40),(28,1,42),(48,2,44)):
            body = Counter({(tick,instrument,key):1,
                            (tick+4,instrument,key+1):1,
                            (tick+8,instrument,key+2):1})
            modules.append((body,[0]))
            score.update(body)

        _serial_world, serial = place(score, modules, 40, 2, placement_kind='z_serial')
        with patch('miaunoteblock.fractal.logic.multi_lr.generic_plan', return_value=modules), \
             patch('miaunoteblock.fractal.logic.multi_lr.plan', return_value=[]):
            world, meta = compile_multi(score, [])

        self.assertEqual(meta['bank_pack_kind'], 'yz_2x2')
        self.assertLess(meta['radius'], serial['radius'])
        self.assertTrue(meta['event_count_exact'])
        self.assertEqual(sum(len(times) for _x,_y,_z,times in meta['sites']), score.total())
        for x,y,z,_times in meta['sites']:
            self.assertNotIn((x,y+1,z), world)

    def test_compile_multi_sweeps_clearance_pads_and_prefers_in_radius(self):
        score = Counter({(0,0,40):1})
        calls = []

        def fake_place(_score, _modules, width, pad):
            calls.append((width,pad))
            radius = 44 if pad == 12 else 50
            world = {(0,0,0):'minecraft:note_block[instrument=harp,note=7,powered=false]',
                     (0,-1,0):'minecraft:stone'}
            meta = {'sites':[(0,0,0,[0])], 'radius':radius, 'volume':len(world)}
            return world, meta

        with patch('miaunoteblock.fractal.logic.multi_lr.generic_plan', return_value=[(score,[0]),(score,[1])]), \
             patch('miaunoteblock.fractal.logic.multi_lr.plan', return_value=[]), \
             patch('miaunoteblock.fractal.logic.multi_lr.place', side_effect=fake_place):
            _world, meta = compile_multi(score, [])

        self.assertEqual(meta['radius'], 44)
        self.assertEqual(meta['clearance_pad'], 12)
        self.assertEqual({pad for _width,pad in calls}, {2,4,6,8,12,18})

    def test_compile_multi_returns_best_over_radius_when_all_candidates_exceed_limit(self):
        score = Counter({(0,0,40):1})

        def fake_place(_score, _modules, width, pad):
            radius = 47 + pad / 100
            world = {(0,0,0):'minecraft:note_block[instrument=harp,note=7,powered=false]',
                     (0,-1,0):'minecraft:stone'}
            meta = {'sites':[(0,0,0,[0])], 'radius':radius, 'volume':len(world)}
            return world, meta

        with patch('miaunoteblock.fractal.logic.multi_lr.generic_plan', return_value=[(score,[0]),(score,[1])]), \
             patch('miaunoteblock.fractal.logic.multi_lr.plan', return_value=[]), \
             patch('miaunoteblock.fractal.logic.multi_lr.place', side_effect=fake_place):
            _world, meta = compile_multi(score, [])

        self.assertGreaterEqual(meta['radius'], 46)
        self.assertEqual(meta['clearance_pad'], 2)
