import unittest
from miaunoteblock.fractal.logic.strategy import STRATEGIES, rank, choose, trigger_candidates, score_layouts, schem_profile, profile_lr_directory
from miaunoteblock.fractal.logic.t_state import TStatePlan, branch_state, scheduler_state


class StrategyTests(unittest.TestCase):
    def test_keep_legacy_and_new_families(self):
        names={s.name for s in STRATEGIES}
        self.assertTrue({'compact-linear','lr-loop','lr-branch','lr-delayed-binary',
                         'lr-sync-cell','lr-shared-clock'} <= names)

    def test_unmeasured_is_not_selected(self):
        rows=rank(events=100,ticks=5000)
        self.assertTrue(any(not row['measured'] for row in rows))
        selected=choose(events=100,ticks=5000)
        self.assertTrue(selected['measured'])

    def test_shared_clock_candidate_requires_regular_period(self):
        regular = trigger_candidates([0, 32, 64, 96])
        irregular = trigger_candidates([0, 32, 70])
        self.assertIn('lr-delayed-binary', {r['name'] for r in regular})
        self.assertNotIn('lr-delayed-binary', {r['name'] for r in irregular})
        cell=next(r for r in regular if r['name']=='lr-sync-cell')
        self.assertFalse(cell['measured'])
        self.assertEqual(cell['state_period'],4)
        long=trigger_candidates([0,128,256,384],clock_periods_rt=(4,),max_cells=4)
        self.assertTrue(any(r.get('cells')==4 and r.get('state_period')==16 for r in long))
        measured=trigger_candidates([0,128,256,384],clock_periods_rt=(4,),max_cells=4,
            measured_costs={('lr-sync-cell',4,4):{'measured':True,'blocks':17}})
        self.assertEqual(measured[0]['blocks'],17)
        self.assertTrue(measured[0]['measured'])

    def test_lr_schematic_profiles_are_measured_and_keep_legacy_templates(self):
        rows=profile_lr_directory('docs/schem/LR')
        names={r['name'] for r in rows}
        self.assertIn('LR-调度器-带延迟的二进制递增器',names)
        self.assertIn('LR-调度器-元胞自动机规则90',names)
        binary=next(r for r in rows if r['name']=='LR-调度器-带延迟的二进制递增器')
        sync=next(r for r in rows if r['name']=='LR-调度器-元胞自动机规则90')
        self.assertTrue(binary['measured'] and sync['measured'])
        self.assertEqual(binary['blocks'],22)
        self.assertEqual(binary['family'],'counter')
        self.assertIn('delayed-carry',binary['capabilities'])
        self.assertEqual(sync['bulbs'],4)
        self.assertIn('synchronous',sync['capabilities'])
        self.assertFalse(binary['compatible'])
        self.assertFalse(sync['compatible'])
        # Standalone schematics are measured component profiles, not full-song
        # layouts; scoring intentionally excludes them from production ranking.
        self.assertEqual(score_layouts([binary,sync]),[])
        full=[dict(binary,compatible=True,radius=42,volume=1000),dict(sync,compatible=True,radius=44,volume=2500)]
        ranked=score_layouts(full)
        self.assertEqual(len(ranked),2)
        synced=score_layouts(full,required_capabilities={'synchronous'})
        self.assertEqual([r['name'] for r in synced],[sync['name']])
        counters=score_layouts(full,required_family='counter')
        self.assertEqual(len(counters),2)
        within=score_layouts(full,max_radius=43)
        self.assertEqual([r['name'] for r in within],[binary['name']])
        under_volume=score_layouts(full,max_volume=2000)
        self.assertEqual([r['name'] for r in under_volume],[binary['name']])

    def test_irregular_trigger_candidate_is_reported(self):
        rows = trigger_candidates([3, 19, 52], allow_irregular=True)
        sparse = next(row for row in rows if row['name'] == 'lr-sparse-decoder')
        self.assertEqual(sparse['gaps_rt'], [32, 66])
        self.assertFalse(sparse['measured'])

    def test_measured_layout_scoring_uses_full_cost_vector(self):
        rows=score_layouts([
            {'name':'loop','measured':True,'blocks':900,'repeaters':400,'supports':100,'volume':3000,'radius':42,'reset_blocks':20},
            {'name':'shared-clock','measured':True,'blocks':800,'repeaters':300,'supports':120,'volume':2800,'radius':44,'reset_blocks':60},
            {'name':'unverified','measured':False,'blocks':10,'repeaters':0}],
            weights={'blocks':1,'repeaters':0.5,'supports':10,'volume':0,'radius':0,'reset_blocks':1})
        self.assertEqual([r['name'] for r in rows],['loop','shared-clock'])
        self.assertEqual(rows[0]['score'],2120)

    def test_t_state_shared_by_branch_and_scheduler(self):
        plan=TStatePlan((10,20,30,40),states=2)
        self.assertEqual([plan.state_at(t) for t in (9,10,19,20,30,40)], [0,1,1,0,1,0])
        self.assertEqual(plan.reset_edges(), ())
        self.assertEqual(TStatePlan((5,10,15),states=2).reset_edges(), (15,))
        self.assertEqual([branch_state(i,2) for i in range(4)], [0,1,0,1])
        self.assertEqual(scheduler_state(5,3), (1,0,1))

    def test_trigger_candidates_validate_clock_and_inputs(self):
        with self.assertRaises(ValueError):
            trigger_candidates([20, 10])
        with self.assertRaises(ValueError):
            trigger_candidates([0, 0])
        with self.assertRaises(ValueError):
            trigger_candidates([0, 12], per_state_blocks=-1)

    def test_prefer_measured_strategy(self):
        selected=choose(events=30,ticks=400,measured={'lr-sync-cell'},
                        preferred={'lr-sync-cell'})
        self.assertEqual(selected['name'],'lr-sync-cell')
