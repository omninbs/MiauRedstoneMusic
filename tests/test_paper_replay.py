"""Offline tests for sparse Paper traces; no server or world required."""
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from simulators.paper_verify.replay import Replay, main


class ReplayTests(unittest.TestCase):
    def setUp(self):
        clk, addr = [0, 1, 0], [-1, 1, 0]
        low = {'block': 'minecraft:repeater', 'powered': False}
        high = dict(low, powered=True)
        zero = {'block': 'minecraft:comparator', 'power': 0}
        seven = dict(zero, power=7)

        def change(tick, pos, before, after, seq=0):
            return dict(kind='change', tick=tick, seq=seq, pos=pos,
                        before=before, after=after)

        self.data = dict(duration_gt=8, playback_end_gt=6,
                         probes={'clk': clk, 'branch.addr': addr, 'idle': [2, 1, 0]},
                         initial=[dict(pos=clk, state=low), dict(pos=addr, state=zero),
                                  dict(pos=[2, 1, 0], state=low)],
                         events=[change(0, clk, low, high, 1),
                                 dict(kind='input', tick=0, seq=0),
                                 change(1, clk, high, low),
                                 change(2, addr, zero, seven, 1),
                                 change(2, clk, low, high),
                                 change(3, clk, high, low),
                                 change(4, clk, low, high),
                                 change(5, addr, seven, zero, 2),
                                 change(5, addr, zero, seven, 3),
                                 change(5, clk, high, low),
                                 dict(kind='note', tick=7, seq=0, pos=addr)],
                         assertions=[dict(tick=7, signal='clk.powered', equals=True),
                                     dict(tick=2, signal='branch.addr.power', equals=5,
                                          upstream=['clk.powered'])])
        self.r = Replay(self.data)

    def test_step_reset_and_filters(self):
        r = self.r
        self.assertIs(r.inspect('clk')['powered'], False)
        self.assertEqual([e['kind'] for e in r.step()], ['input', 'change'])
        self.assertEqual(r.tick, 0)
        self.assertIs(r.inspect('0,1,0')['powered'], True)
        self.assertEqual([e['seq'] for e in r.trace([-1, 1, 0], 5, 5)], [2, 3])
        self.assertEqual(len(r.trace(kind='note')), 1)
        self.assertEqual(r.inspect('branch.addr', 5)['power'], 7)
        self.assertEqual(r.tick, 0)
        r.step(100)
        self.assertEqual(r.tick, 7)
        self.assertEqual(r.step(), [])
        r.reset()
        self.assertEqual(r.tick, -1)
        self.assertEqual(r.step(8), r.trace())

    def test_assertions_and_upstream(self):
        failure = self.r.first_divergence()
        self.assertEqual((failure['tick'], failure['expected'], failure['actual']), (2, 5, 7))
        self.assertEqual(failure['upstream'][0]['last_change']['tick'], 2)
        self.assertEqual(failure['last_change']['seq'], 1)
        self.data['assertions'] = [dict(tick=0, signal='clk.powered', equals=1)]
        self.assertIsNotNone(Replay(self.data).first_divergence())
        self.data['assertions'][0]['equals'] = True
        self.assertIsNone(Replay(self.data).first_divergence())
        self.data['assertions'][0].update(signal='clk.missing', equals=None)
        self.assertTrue(Replay(self.data).first_divergence()['missing'])

    def test_coverage(self):
        c = self.r.coverage()
        self.assertEqual(c['clocks']['clk']['periods_gt'], [2, 2])
        self.assertEqual(c['branch_addresses']['branch.addr'], [0, 7])
        self.assertEqual(c['unchanged'], ['idle'])
        self.assertEqual(c['post_playback_counts'], {'note': 1})
        self.assertEqual(c['probes']['branch.addr']['rising_gt'], [2])
        self.assertEqual(self.r.tick, -1)
        json.dumps(c)

    def test_waveform_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / 'trace.json'
            source.write_text(json.dumps(self.data), encoding='utf-8')
            output = Path(tmp) / 'out.csv'
            self.assertEqual(main([str(source), 'waveform', str(output), 'clk.powered',
                                   'branch.addr.power', '--start', '1', '--end', '3']), 0)
            self.assertEqual(output.read_text().splitlines(),
                             ['tick,clk.powered,branch.addr.power', '1,false,0',
                              '2,true,7', '3,false,7'])
            with redirect_stdout(io.StringIO()) as stdout:
                self.assertEqual(main([str(source), 'first-divergence']), 1)
            self.assertEqual(json.loads(stdout.getvalue()), self.r.first_divergence())

    def test_note_counts_are_per_gt(self):
        self.data['events'].append(dict(kind='note', tick=7, seq=1, pos=[-1, 1, 0]))
        signal = 'branch.addr.notes'
        self.data['assertions'] = [dict(tick=7, signal=signal, equals=2)]
        replay = Replay(self.data)
        self.assertEqual(replay.watch(signal, 6),
                         [{'tick': 6, signal: 0}, {'tick': 7, signal: 2}])
        self.assertIsNone(replay.first_divergence())
        self.data['assertions'][0]['equals'] = 1
        self.assertEqual(len(Replay(self.data).first_divergence()['events']), 2)

    def test_component_hints(self):
        self.data['initial'].extend([
            dict(pos=[4, 1, 0], state=dict(block='minecraft:comparator', power=0)),
            dict(pos=[5, 1, 0], state=dict(block='minecraft:waxed_copper_bulb', lit=False))])
        self.data['probes']['branch2'] = [4, 1, 0]
        self.data['playback_end_gt'] = 4
        self.assertEqual(Replay(self.data).coverage()['hints'], {
            'silent_comparators': ['branch2'], 'unchanged_bulbs': ['5,1,0'],
            'unpowered_repeaters': ['idle'], 'untriggered_branches': ['branch2'],
            'clocks_after_playback': ['clk']})

    def test_boundaries(self):
        self.assertEqual(self.r.watch('branch.addr.power', 7),
                         [{'tick': 7, 'branch.addr.power': 7}])
        with self.assertRaises(ValueError):
            self.r.step(-1)
        with self.assertRaises(ValueError):
            self.r.watch('clk.powered', 3, 2)
        with self.assertRaises(ValueError):
            self.r.inspect('clk', 8)
        with self.assertRaises(ValueError):
            Replay(dict(self.data, duration_gt=7))


if __name__ == '__main__':
    unittest.main()
