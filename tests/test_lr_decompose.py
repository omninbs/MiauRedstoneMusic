"""LR 分解：共享链、差集和实际激活时间。"""
import json
import sys
import unittest
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from miaunoteblock.fractal.logic import (analyze_lr, compare_lr_segments,
    find_similar_branch_plans, replay_lr, song_columns)
from miaunoteblock.fractal.logic.copper_song import build_lr_song
from miaunoteblock.fractal.logic.lr_fit import _fold_map
from miaunoteblock.fractal.nbs import NotePoint, Song


def song(text):
    return Song('test', 10, len(text), False,
                [NotePoint(t, 0, int(c) + 33) for t, c in enumerate(text) if c != '.'])


class TestDecompose(unittest.TestCase):
    def check_replay(self, source):
        report = json.loads(json.dumps(analyze_lr(source)))
        cols = song_columns(source, detailed=True)
        original = Counter((n.tick, (*n.tone, n.layer)) for n in source.notes)
        folded = _fold_map(report, cols)
        self.assertEqual(folded.total(), report['saved_notes'])
        self.assertLessEqual(folded, original)
        replay = original - folded
        kept = song('')
        kept.notes = [NotePoint(t, *tone) for t, tone in replay.elements()]
        self.assertEqual(song_columns(replay_lr(kept, report), detailed=True), cols)
        if report['nested']:
            return report
        for plan in report['branches']:
            for t in plan['activation_ticks'][1:]:
                for k in plan['shared_offsets']:
                    replay.update((t + k, tone) for tone in cols[plan['a'] + k])
                for region in plan['regions']:
                    for row in region['rows']:
                        replay.update((t + row['offset'], tuple(n)) for n in row['shared'])
        for run in report['loops']:
            tone = (*run['tone'], run['velocity'], run['panning'], run['layer'])
            replay.update((run['start'] + k, tone) for k in range(1, run['notes']))
        for voice in report['voices']:
            a, *targets = voice['activation_ticks']
            for offset, src, layers in voice['events']:
                self.assertGreater(replay[a + offset, tuple(src)], 0)
                for t, layer in zip(targets, layers, strict=True):
                    replay[t + offset, (*src[:-1], layer)] += 1
        for t, src, velocity, layer in report['metadata_patches']:
            replay[t, tuple(src)] -= 1
            replay[t, (src[0], src[1], velocity, src[3], layer)] += 1
        self.assertEqual(original, replay)
        return report

    def test_combined_motifs(self):
        # AAB AAC AAB AAD，子模块必须在外层引用之前还原。
        s = song(''.join('12341234'+x for x in ('5678','9876','5678','8976')))
        flat = analyze_lr(s, max_depth=1)
        r = self.check_replay(s)
        self.assertEqual(flat['saved_notes'], r['level_saved_notes'])
        self.assertGreater(r['saved_notes'], flat['saved_notes'])
        self.assertEqual(r['saved_nested_notes'], sum(x['saved_notes'] for x in r['nested']))
        self.assertTrue(all(x['net_blocks'] > x['link_cost'] for x in r['nested']))
        with self.assertRaises(ValueError):
            analyze_lr(s, max_depth=0)

    def test_lr9(self):
        s = song('015420320236015420450236')
        p, = self.check_replay(s)['branches']
        self.assertEqual((p['similarity'], p['splits'], p['saved_notes']), (10/12, 1, 10))
        region, = p['regions']
        self.assertEqual((region['start'], region['end'], region['merge']), (6, 8, 'LR9_observer'))
        for side, expected in [('a_only', [3, 2]), ('b_only', [4, 5])]:
            self.assertEqual([r[side][0][1]-33 for r in region['rows']], expected)
        self.assertTrue(find_similar_branch_plans(s, max_splits=1))
        self.assertFalse(find_similar_branch_plans(s, tolerance=0.16))
        self.assertEqual(build_lr_song(s)[2]['kept_notes'], 24)

    def test_scheduler(self):
        for text, ticks in [('1234...1234.....1234', [0, 7, 16]), ('1234' * 5, [0, 4, 8, 12, 16])]:
            p, = self.check_replay(song(text))['branches']
            self.assertEqual(p['activation_ticks'], ticks)
            self.assertEqual((p['control'], p['similarity'], p['gate_cost']), ('scheduler', 1, 0))

    def test_chord(self):
        s = song('01234567890123456789')
        s.notes.extend([NotePoint(t, 0, 50, layer=1) for t in (5, 15, 15)])
        p, = self.check_replay(s)['branches']
        r, = p['regions']
        self.assertEqual((r['kind'], r['control'], p['saved_notes']), ('supplement', 'enable_b', 11))
        self.assertEqual(len(r['rows'][0]['b_only']), 1)

    def test_replacement_and_two_regions(self):
        s = song('01234567890103456709')
        p, = self.check_replay(s)['branches']
        self.assertEqual([r['kind'] for r in p['regions']], ['replace', 'replace'])
        self.assertEqual(p['split_offsets'], [2, 8])
        p = compare_lr_segments(song('12342345'), 0, 4, 4)
        self.assertEqual(p.report()['similarity'], 0)
        self.assertIsNone(p.regions[0]['merge'])

    def test_alternating_layers_and_fit(self):
        s = song('')
        for rep in range(3):
            for i in range(8):
                tick = 8 * rep + i
                layer = 4 * rep + i % 2
                s.notes.extend([NotePoint(tick, 0, 33+i, layer=layer),
                                NotePoint(tick, 13, 33+i, velocity=75, layer=layer+2),
                                NotePoint(tick, 1, 40+rep, layer=15)])
        report = self.check_replay(s)
        self.assertEqual(report['rhythm']['fitted_groups'], 24)
        self.assertEqual(report['saved_voice_notes'], 32)
        self.assertEqual(report['voices'][0]['activation_ticks'], [0, 8, 16])
        baseline = analyze_lr(s, cross_layer=False)
        self.assertEqual(baseline['saved_loop_notes'], 21)  # 三段独立的低音延音
        self.assertEqual(report['saved_notes'] - baseline['saved_notes'], 32)

    def test_missing_fit_slot(self):
        s = song('')
        for i in range(8):
            s.notes.extend([NotePoint(i, 0, 33+i), NotePoint(i, 13, 33+i, layer=1),
                            NotePoint(8+i, 0, 33+i, layer=3),
                            NotePoint(8+i, 13, 33+i, velocity=60, layer=4)])
        self.assertEqual(self.check_replay(s)['saved_notes'], 16)
        s.notes = [n for n in s.notes if n.layer != 4]
        self.assertEqual(self.check_replay(s)['saved_voice_notes'], 8)

    def test_far_layers_and_dynamics(self):
        s = song('')
        for t in range(24):
            s.notes.append(NotePoint(t, 0, 33 + t % 8, velocity=95-t, layer=(t*307)%997))
        plan, = self.check_replay(s)['branches']
        self.assertEqual(plan['activation_ticks'], [0, 8, 16])
        self.assertEqual(compare_lr_segments(s, 0, 8, 8).report()['similarity'], 1)
        s.notes[11] = NotePoint(11, 0, 52, layer=677)
        self.assertEqual(compare_lr_segments(s, 0, 8, 8).report()['split_offsets'], [3])
        self.check_replay(s)

    def test_fading_sustain(self):
        s = song('')
        s.notes = [NotePoint(t, 0, 45, velocity=100-5*t, layer=t*91) for t in range(10)]
        self.assertEqual(self.check_replay(s)['saved_loop_notes'], 9)

    def test_loop(self):
        self.assertEqual(self.check_replay(song('3333333333'))['saved_loop_notes'], 9)


if __name__ == '__main__':
    unittest.main()
