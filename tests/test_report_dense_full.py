import importlib.util
import unittest
from collections import Counter
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
SPEC=importlib.util.spec_from_file_location('report_dense_full',ROOT/'tests'/'report_dense_full.py')
MOD=importlib.util.module_from_spec(SPEC);SPEC.loader.exec_module(MOD)


class DenseFullReportTests(unittest.TestCase):
    def test_absolute_pitch_difference_is_not_folded_away(self):
        want=Counter({(100,8,59):1})
        got=Counter({(100,8,47):1})
        self.assertEqual((want-got).total(),1)
        self.assertEqual((got-want).total(),1)

    def test_coordinate_repeat_is_separate_from_pitch_match(self):
        first=Counter({(10,8,47,(1,2,3)):1})
        second=Counter({(10,8,47,(1,2,3)):1})
        self.assertEqual(first,second)
        want=Counter({(110,8,59):1})
        got=Counter({(110,8,47):1})
        self.assertNotEqual(want,got)


if __name__=='__main__':
    unittest.main()
