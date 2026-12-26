"""Offline regression for native source time and physical reuse."""
from collections import Counter
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import pynbs
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from miaunoteblock.fractal.logic.native_lr import compile_native, select_native, split
from simulators.paper_verify.score20 import expected_native


def fixture(tempo):
    song = pynbs.new_file(tempo=tempo)
    for j in range(4):
        for i in range(2):
            song.notes.append(pynbs.Note(j*128+5,i,0,40))
        song.notes.append(pynbs.Note(j*128+6,0,1,36+j%2))
    song.notes.append(pynbs.Note(1510,0,3,45))
    return patch('pynbs.read',return_value=song)


class NativeClock(unittest.TestCase):
    def test_native(self):
        with fixture(25):
            w,m = compile_native('test')
            oracle = expected_native('test')
        with fixture(9):
            v,n = compile_native('test')
            self.assertEqual(oracle,expected_native('test'))
        self.assertEqual(w,v)
        self.assertEqual(m['sound_lead_gt'],n['sound_lead_gt'])
        self.assertEqual([m['tick_rate'],n['tick_rate']],[50,18])
        self.assertEqual(min(oracle),(10,0,40))
        self.assertEqual(oracle[10,0,40],2)
        self.assertEqual(m['length'],1511)
        self.assertEqual(m['banks'],dict(A=1,B=1,Loop=2,Main=1))
        self.assertEqual(sum('note_block[' in s for s in w.values()),5)

    def test_multiset(self):
        with fixture(25):
            score = expected_native('test')
        banks = split([(t//2,i,k) for t,i,k in score.elements()],128)
        starts = dict(A=[0,2],B=[1,3],Loop=range(4),Main=[0])
        self.assertEqual(score,Counter((2*(128*j+t),i,k) for name,c in banks.items()
                                       for j in starts[name] for t,i,k in c.elements()))

    def test_short(self):
        short = pynbs.new_file(tempo=25)
        short.notes = [pynbs.Note(5,0,0,34),pynbs.Note(6,0,0,38)]
        with patch('pynbs.read',return_value=short):
            w,m = select_native('test',widths=[44])
        self.assertEqual((m['circuit'],m['notes'],m['length']),('linear',2,7))
        self.assertFalse(any('bulb' in s for s in w.values()))

    def test_partial_banks_without_main(self):
        for keys, expected in [([40]*4, {'A':0,'B':0,'Loop':1,'Main':0}),
                               ([40,41]*2, {'A':1,'B':1,'Loop':0,'Main':0})]:
            song = pynbs.new_file(tempo=25)
            song.notes = [pynbs.Note(128*j+5,0,0,k) for j,k in enumerate(keys)]
            with patch('pynbs.read',return_value=song):
                world,m = select_native('test', widths=[44], periods=[128])
            self.assertEqual(m['banks'],expected)
            self.assertEqual(sum('note_block[' in s for s in world.values()),sum(expected.values()))

    def test_unsupported_instrument_is_reported_and_skipped(self):
        with fixture(25) as reader:
            reader.return_value.notes.append(pynbs.Note(1511,0,21,43))
            world, meta = select_native('test')
            self.assertTrue(world)
            self.assertTrue(any(w['kind'] == 'unsupported-instrument'
                                and w['tick'] == 1511 for w in meta['warnings']))


if __name__=='__main__':
    unittest.main()
