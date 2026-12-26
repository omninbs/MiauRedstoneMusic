import unittest
from miaunoteblock.fractal.logic.wire_audit import audit_world, count_cost

class WireAuditTests(unittest.TestCase):
    def test_declared_none_wires_do_not_join(self):
        w={(0,0,0):'minecraft:redstone_wire[east=none,west=none,north=none,south=none,power=0]',
           (1,0,0):'minecraft:redstone_wire[east=none,west=none,north=none,south=none,power=0]'}
        self.assertEqual(audit_world(w), [])
    def test_side_component_is_reported(self):
        w={(0,0,0):'minecraft:redstone_wire[east=side,west=none,north=none,south=none,power=0]',
           (1,0,0):'minecraft:repeater[facing=north,delay=1,locked=false,powered=false]'}
        self.assertEqual(audit_world(w)[0]['kind'], 'component_side')
    def test_cost(self):
        self.assertEqual(count_cost({(0,0,0):'minecraft:repeater[facing=north]'}), {'repeater':1})
