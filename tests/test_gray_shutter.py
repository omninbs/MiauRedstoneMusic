import unittest
from collections import Counter

from miaunoteblock.fractal.logic.dispatch_emitter import emit_gray_dispatch
from miaunoteblock.fractal.logic.dispatch_ir import DispatchCall,DispatchProgram,ModuleSpec
from miaunoteblock.fractal.logic.gray_shutter import GrayShutterBank
from miaunoteblock.fractal.logic.multi_lr import place
from miaunoteblock.fractal.logic.shutter import terminal_layouts


class GrayShutterTests(unittest.TestCase):
    def setUp(self):
        self.masks = [3,5,7,9]
        self.starts = [0,64,128,192]
        self.voices = [Counter({(0,2,40+i):1}) for i in range(4)]

    def test_chord_program_common_notes_and_cost(self):
        parts = [ModuleSpec(str(j),payload=tuple((0,2,40+i) for i in range(4) if m>>i&1))
                 for j,m in enumerate(self.masks)]
        prog = DispatchProgram(parts,[DispatchCall(t,str(j)) for j,t in enumerate(self.starts)])
        def build(**opts):
            return emit_gray_dispatch(prog,period=64,cycles=4,**opts)
        plain = build(share_outputs=False)
        shared = build()
        w,m = build(shutters=True)
        self.assertTrue(m['shared_outputs'])
        self.assertEqual(m['physical_masks'],self.masks)
        self.assertEqual([len(x['sites']) for x in (plain[1],shared[1],m)],[9,4,4])
        self.assertLess(m['radius'],46)
        for old,info in (plain,shared):
            self.assertLess(len(w),len(old))
            self.assertLess(m['volume'],info['volume'])
            self.assertLess(sum('repeater[' in s for s in w.values()),
                            sum('repeater[' in s for s in old.values()))
        bank = m['routes'][0]['bank']
        self.assertEqual(bank['layout'],'gray_shutter')
        self.assertEqual(bank['gray_codes'],[0,1,3,2])
        self.assertEqual(bank['controlled'],[1,2,3])
        self.assertEqual(sum(t[2]==-1 for t in bank['gray_literals']),1)
        self.assertTrue(all('piston[' in w[p] for p in bank['pistons']))
        self.assertEqual([s[3] for s in bank['muted']],[[64,192],[0,192],[0,64,128]])

    def test_every_nonconstant_four_slot_pattern(self):
        for flags in range(1,15):
            masks = [1+2*((flags>>j)&1) for j in range(4)]
            bank = GrayShutterBank(self.voices[:2],masks)
            w,m = place(bank.expand(self.starts),[(bank,self.starts)],40,0)
            info = m['routes'][0]['bank']
            x,y,z,silent = info['muted'][0]
            played, = [ts for a,b,c,ts in m['sites'] if (a,b,c)==(x,y,z)]
            self.assertEqual(silent,[t for t,k in zip(self.starts,masks) if k==1])
            self.assertEqual(sorted(silent+played),self.starts)
            self.assertNotIn((x,y+1,z),w)
            self.assertEqual(info['gray_literals'][0][2]==-1,flags in (5,10))

    def test_held_address_reuses_counter_and_preserves_multiplicity(self):
        calls = [64*j for j in range(8)]
        masks = [m for m in self.masks for _ in range(2)]
        voices = [v.copy() for v in self.voices]
        voices[0].update(self.voices[0])
        bank = GrayShutterBank(voices,masks)
        w,m = place(bank.expand(calls),[(bank,calls)],40,0)
        info = m['routes'][0]['bank']
        self.assertEqual(info['gray_hold'],2)
        self.assertEqual(info['gray_codes'],[0,0,1,1,3,3,2,2])
        self.assertEqual(info['gray_literals'][0][2],-1)
        self.assertEqual(sum(ts==calls for x,y,z,ts in m['sites']),2)
        self.assertEqual(sum(len(ts) for x,y,z,ts in info['muted']),14)
        self.assertEqual(sum('note_block[' in s for s in w.values()),5)

    def test_reject_unsafe_clocks_and_multinote_groups(self):
        with self.assertRaises(ValueError):
            GrayShutterBank([self.voices[0],self.voices[1]+self.voices[2]],[1,3,3,1])
        with self.assertRaises(ValueError):
            GrayShutterBank([self.voices[0],Counter({(1,2,40):1})],[1,3,3,1])
        bank = GrayShutterBank(self.voices,self.masks)
        with self.assertRaises(ValueError):
            bank.emit(self.starts,bank.required(self.starts)+1,40)
        with self.assertRaises(ValueError):
            bank.required([0,64,129,192])

    def test_dispatch_keeps_electronic_fallback(self):
        modules = [ModuleSpec(str(i),payload=((0,2,40+i),(4,2,44+i))) for i in range(2)]
        prog = DispatchProgram(modules,[DispatchCall(t,str(i%2)) for i,t in enumerate(self.starts)])
        kwargs = dict(period=64,cycles=4)
        self.assertEqual(emit_gray_dispatch(prog,**kwargs),
                         emit_gray_dispatch(prog,shutters=True,**kwargs))

    def test_bend_accounts_for_remaining_delay(self):
        meta = dict(ear=(0,0,0),sound_lead_gt=1)
        candidates = list(terminal_layouts({},meta,(0,0,0,0),[(15,(2,40),(2,41))],[0,64]))
        self.assertTrue(candidates)
        for w,sites,info in candidates:
            delays = [int(s.split('delay=')[1][0]) for (x,y,z),s in w.items()
                      if x==0 and 'repeater[' in s]
            self.assertEqual(len(delays),info['run'])
            self.assertEqual(sum(delays),min(4*info['run'],10))
            self.assertEqual(info['approach_rt'],sum(delays))
            self.assertEqual(sorted(ts for *_,ts in sites),[[15],[79]])
