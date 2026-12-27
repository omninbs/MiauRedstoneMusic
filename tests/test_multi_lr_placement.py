from unittest import TestCase

from miaunoteblock.fractal.logic.placement import ear_radius, translate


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
