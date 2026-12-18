import unittest
from collections import Counter
from miaunoteblock.fractal.logic.piano_conv import correlate, periods

class PianoTests(unittest.TestCase):
    def test_channels(self):
        x={0:Counter({(0,40):3}),73:Counter({(0,40):2,(1,40):9,(0,43):1})}
        self.assertEqual(correlate(x,0,74),Counter({(73,0):2,(73,3):1}))
        self.assertEqual(periods(x,0,74),[73])

    def test_quiet_channel_survives_dense_accompaniment(self):
        from miaunoteblock.fractal.logic.piano_conv import multiscale
        x={t:{(1,35):3} for t in range(125)}
        x[0][0,40]=1
        x[171]={(0,40):1}
        self.assertNotIn(171,periods(x,0,172))
        self.assertIn(171,multiscale(x,0,172))
        x[0][0,40]=0
        self.assertNotIn(171,multiscale(x,0,172))

    def test_shift_only(self):
        x={0:{(0,40):1},65:{(0,38):1}}
        self.assertEqual(correlate(x,0,66)[65,-2],1)
        self.assertEqual(periods(x,0,66),[])
