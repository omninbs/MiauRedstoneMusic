import unittest
from miaunoteblock.fractal.logic.concurrency import (split_chord, split_parallel_events,
    expand_parallel_events, concurrency_plan)


class ConcurrencyTests(unittest.TestCase):
    def test_split_preserves_order_and_multiplicity(self):
        groups = split_chord(('a','b','c','d','e','f'), 3)
        self.assertEqual(groups, (('a','b','c'), ('d','e','f')))
        events = split_parallel_events([(12, ('a','b','c','d'))], 3)
        self.assertEqual([(x.tick,x.index,x.notes) for x in events],
                         [(12,0,('a','b','c')),(12,1,('d',))])
        self.assertEqual(expand_parallel_events(events),
                         ((12,'a'),(12,'b'),(12,'c'),(12,'d')))

    def test_plan_keeps_conveyor_as_unmeasured_candidate(self):
        plan = concurrency_plan(6)
        self.assertEqual(plan['branch_copies'], 2)
        self.assertFalse(plan['conveyor_measured'])
        self.assertEqual(plan['recommended'], 'branch-copies')
        self.assertEqual(concurrency_plan(30)['conveyor_estimated_blocks'], 25)

    def test_invalid_capacity(self):
        with self.assertRaises(ValueError):
            split_chord(('a',), 0)
        with self.assertRaises(ValueError):
            concurrency_plan(-1)


if __name__ == '__main__':
    unittest.main()
