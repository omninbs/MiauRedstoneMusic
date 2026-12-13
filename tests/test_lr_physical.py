import unittest
from test_lr_decompose import song
from miaunoteblock.fractal.logic.physical import compile_phrase, ripple, get


class Physical(unittest.TestCase):
    def test_palette_zero(self):
        for name, pos in [('LR10',(9,0,7)), ('LR9',(14,0,4)), ('LR1',(7,0,4))]:
            self.assertEqual(get(name).blocks[pos], 'minecraft:light_gray_wool')

    def test_cost(self):
        for text, name, saved in [('0'*10+'5'*14,'LR10',33),
                                  ('015420320236015420450236','pair',14),
                                  ('123456123987','linear',0)]:
            blocks, stats = compile_phrase(song(text))
            self.assertEqual((stats['choice'],stats['saved_blocks']), (name,saved))
            self.assertEqual(len(blocks), min(stats['blocks'].values()))
            self.assertIn('lever', blocks[stats['lever']])

    def test_dispatch_cost_and_identity(self):
        from miaunoteblock.fractal.logic.dispatch import dispatch4
        from miaunoteblock.fractal.nbs import NotePoint, Song
        for rounds, gap, cycle, length, expected in [(2,24,96,4,196),
                                                     (4,9,32,8,243),
                                                     (8,16,32,16,386)]:
            with self.subTest(rounds=rounds):
                bank = [[(inst, 33+(i*4+j)%25) for j in range(length)]
                        for i,inst in enumerate((0,1,13,15))]
                notes = [NotePoint(i//2*cycle+i%2*gap+j, *tone, layer=i%3)
                         for i in range(4*rounds) for j,tone in enumerate(bank[i%4])]
                src = Song('test', 10, notes[-1].tick+1, False, notes)
                world, stats = compile_phrase(src)
                verified, timing = dispatch4(bank, gap=gap, cycle=cycle,
                                             rounds=rounds, feedback=True)
                self.assertEqual(world, verified)
                self.assertEqual(stats['choice'], f'feedback4x{rounds}')
                self.assertEqual(stats['lead_gt'], 16)
                self.assertEqual(len(world), expected)
                self.assertEqual(timing['starts_gt'], [2*n.tick for n in notes[::length]])
                notes[-1] = NotePoint(notes[-1].tick, 2, 42)
                self.assertNotIn(f'feedback4x{rounds}', compile_phrase(src)[1]['blocks'])

    def test_dispatch_edges(self):
        from miaunoteblock.fractal.logic.dispatch import dispatch4
        bank = [[(0,33)]] * 4
        for bad in [dict(rounds=3), dict(cycle=12, gap=6, feedback=True),
                    dict(gap=5), dict(gap=91), dict(cycle=129)]:
            with self.assertRaises(ValueError):
                dispatch4(bank, **bad)
        # Two separated identical rounds; move one start by one tick.
        text = ('0123' + '.'*20 + '1234' + '.'*68 + '2345' + '.'*20 + '3456' + '.'*68)*2
        self.assertEqual(compile_phrase(song(text))[1]['choice'], 'feedback4x2')
        self.assertEqual(compile_phrase(song(text[:24]+'.'+text[24:]))[1]['choice'], 'linear')
        self.assertEqual(compile_phrase(song('0....1'))[1]['blocks'], {'linear': 10})

    def test_corner(self):
        w = ripple([(0,0,0),(0,0,-2),(-2,0,-2)])
        self.assertIn('facing=south',w[0,0,-1])
        self.assertIn('facing=east',w[-1,0,-2])
        with self.assertRaises(ValueError):
            ripple([(0,0,0),(2,0,0),(0,0,0)])


if __name__ == '__main__':
    unittest.main()
