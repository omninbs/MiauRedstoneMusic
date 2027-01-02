import unittest
from collections import Counter
from itertools import product

from miaunoteblock.fractal.logic.aligned_gray import program_for_links, refine_gray
from miaunoteblock.fractal.logic.aligned_lr import edited_links, used_links, connected_changes
from miaunoteblock.fractal.logic.gray_bank import GrayBank
from miaunoteblock.fractal.logic.dispatch_ir import DispatchCall, DispatchProgram, ModuleSpec
from miaunoteblock.fractal.logic.dispatch_emitter import emit_gray_dispatch, _shared_outputs
from miaunoteblock.fractal.logic.gray_program import GrayProgram
from miaunoteblock.fractal.logic.joint_lr import expand, joint_allocation


class GrayTests(unittest.TestCase):
    def test_partial_fork_respects_polarity_and_hold(self):
        # Two private conditions plus a shared low bit. Double each
        # instruction so the actual reader needs a one-bit shift.
        masks = [m for m in (3,0,0,2,0,0,0,1) for _ in range(2)]
        voices = [Counter({(0,2,40+i):2}) for i in range(2)]
        calls = list(range(0,16*64,64))
        bank = GrayBank(voices,masks,fork=True)
        self.assertEqual(bank.fork,(0,1,1,0))
        self.assertEqual(bank.program.hold,2)
        _,sites,meta = bank.emit(calls,bank.required(calls),40)
        self.assertEqual(meta['gray_literals'],[(0,0,1,0),(0,0,2,0),(1,0,3,0)])
        self.assertEqual(len(sites),4)
        self.assertEqual(Counter(t for *_,ts in sites for t in ts),
                         Counter({t:2*m.bit_count() for t,m in zip(calls,masks)}))
        self.assertIsNone(GrayProgram((),(((3,0),),((5,1),)),1).fork())
        self.assertIsNone(GrayProgram((),(((3,0),),((7,0),)),1).fork())
        self.assertEqual(GrayProgram((),(((7,2),),((11,10),)),1).fork(),(0,1,3,2))

    def test_fork_order_keeps_logical_voices(self):
        flags = [int(g&7==2) | (2 if g&9==0 else 0) | 4
                 for g in [j^(j>>1) for j in range(16)]]
        voices = [Counter({(1,2,40+i):1}) for i in range(3)]
        bank = GrayBank(voices,flags,fork=True)
        self.assertEqual(bank.fork,(1,0,1,0))
        calls = [64*j for j in range(16)]
        _,sites,meta = bank.emit(calls,bank.required(calls),40)
        for i,(_,_,_,ts) in enumerate(sites):
            self.assertEqual(ts,[1+t for t,m in zip(calls,flags) if m>>i&1])
            self.assertEqual(meta['voices'][i]['calls'],[t-1 for t in ts])

    def test_chained_products_before_or(self):
        for masks,edges in [([7,0,0,4,4,0,0,6],2),
                            ([1,0,3,2,0,2,2,1,0,1,3,0,1,2,0,2],1)]:
            calls = [64*j for j in range(len(masks))]
            voices = [Counter({(0,2,40+i):1}) for i in range(max(masks).bit_length())]
            bank = GrayBank(voices,masks,cascade=True)
            isolated = GrayBank(voices,masks)
            _,sites,meta = bank.emit(calls,bank.required(calls),40)
            _,plain,other = isolated.emit(calls,isolated.required(calls),40)
            self.assertEqual([s[3] for s in sites],[s[3] for s in plain])
            self.assertEqual(len(meta['gray_cascades']),edges)
            self.assertFalse(other['gray_cascades'])
            self.assertLess(len(meta['gray_literals']),len(other['gray_literals']))
            actual = {}
            for i,order,parent in bank.flow:
                for t in order:
                    mask,value = actual[parent] if parent and t==order[0] else (0,0)
                    for a,b,bit,v in meta['gray_literals']:
                        if (a,b)==(i,t):
                            self.assertFalse(mask & (1<<bit))
                            mask |= 1<<bit
                            value |= v<<bit
                    actual[i,t] = mask,value
            self.assertEqual(actual,{(i,t):term for i,terms in enumerate(bank.program.terms)
                                     for t,term in enumerate(terms)})
            for code,expected in zip(bank.program.codes,masks):
                active = {i for (i,t),(mask,value) in actual.items() if code&mask==value}
                self.assertEqual(sum(1<<i for i in active),expected)

    def test_opposite_polarity_and_cycles(self):
        opposite = GrayProgram((),(((1,0),),((3,1),)),1)
        self.assertFalse(any(parent for _,_,parent in opposite.cascades()))
        cycle = GrayProgram((),(((1,0),(3,1)),((1,1),(3,0))),1)
        plan = list(cycle.cascades())
        self.assertEqual(sorted(i for i,_,_ in plan),[0,1])
        self.assertIsNone(plan[0][2])
        self.assertIsNotNone(plan[1][2])

    def test_merged_outputs_preserve_overlapping_copies(self):
        a,b = (1,2,40),(1,2,41)
        voices = [Counter({a:2,b:1}),Counter({a:1}),Counter({a:1})]
        masks = [1,6,7,0,1,1,6,7]
        starts = list(range(0,512,64))
        for union in (True,False):
            parts,flags = _shared_outputs(voices,masks,union=union)
            self.assertEqual(GrayBank(parts,flags).expand(starts),
                             GrayBank(voices,masks).expand(starts))
            self.assertEqual(len(parts),3 if union else 2)

    def test_disjoint_dispatch_reuses_physical_boxes(self):
        common = tuple((t,2,40+t%4) for t in range(10))
        modules = [ModuleSpec(str(j),common+((10,2,50+j),)) for j in range(4)]
        for masks,count,readers in [([3,12,12,3,3,12,12,3],24,2),
                                    ([3,3,12,12,12,15,3,0],44,5)]:
            calls = [DispatchCall(64*t,str(j)) for t,mask in enumerate(masks)
                     for j in range(4) if mask>>j&1]
            prog = DispatchProgram(modules,calls)
            prior,base = emit_gray_dispatch(prog,period=64,cycles=8,share_outputs=False)
            world,meta = emit_gray_dispatch(prog,period=64,cycles=8)
            self.assertTrue(meta['shared_outputs'])
            self.assertEqual(meta['output_masks'],masks)
            self.assertEqual(len(meta['routes'][0]['bank']['gray_readers']),readers)
            self.assertEqual(sum('note_block[' in s for s in world.values()),count)
            self.assertLess(len(world)-count,len(prior)-44)
            self.assertLess(meta['volume']-len(world),base['volume']-len(prior))
            def events(w,m):
                return Counter((t,w[x,y,z]) for x,y,z,ts in m['sites'] for t in ts)
            self.assertEqual(events(prior,base),events(world,meta))

    def test_dispatch_addresses_silence_and_unisons(self):
        modules = [ModuleSpec('A',((0,2,40),(4,2,43)),address=5),
                   ModuleSpec('B',((0,2,45),),address=2),ModuleSpec('empty',address=7)]
        calls = [DispatchCall(192,'A'),DispatchCall(0,'A'),DispatchCall(0,'B'),
                 DispatchCall(64,'empty'),DispatchCall(0,'A')]
        program = DispatchProgram(modules,calls,address_bits=3)
        world,m = emit_gray_dispatch(program,period=64,cycles=4)
        self.assertEqual(m['output_lanes'],[(2,0),(5,0),(5,1)])
        self.assertEqual(m['output_masks'],[7,0,0,2])
        self.assertEqual(sum('note_block[' in s for s in world.values()),5)
        self.assertEqual(Counter(t for *_,ts in m['sites'] for t in ts),
                         {0:3,4:2,192:1,196:1})
        for call in (DispatchCall(1,'A'),DispatchCall(256,'B'),DispatchCall(128,'A',address=2)):
            with self.assertRaises(ValueError):
                emit_gray_dispatch(DispatchProgram(modules,calls+[call],address_bits=3),
                                   period=64,cycles=4)

    def test_every_eight_launch_boolean_program(self):
        for flags in product((0,1),repeat=8):
            masks = [v|((1-v)<<1) for v in flags]
            program = GrayProgram.compile(masks,2)
            for j,expected in enumerate(masks):
                i = j//program.hold
                self.assertEqual(program.codes[j],i^(i>>1))
                self.assertEqual(program.decode(program.codes[j]),expected)
                for terms in program.terms:
                    self.assertLessEqual(sum(program.codes[j]&m==v for m,v in terms),1)

    def test_all_256_physical_masks_except_empty_voice(self):
        voice = Counter({(0,2,40):2})
        calls = [64*j for j in range(8)]
        for bits in range(1,256):
            bank = GrayBank([voice],[(bits>>j)&1 for j in range(8)])
            w,sites,m = bank.emit(calls,bank.required(calls),40)
            self.assertEqual(len(sites),2)
            expected = [t for j,t in enumerate(calls) if bits>>j&1]
            self.assertEqual([p[3] for p in sites],[expected,expected])
            for x,y,z in m['gray_readers']:
                self.assertIn('mode=compare',w[x,y,z])
                self.assertIn('repeater',w[x+1,y,z])
                self.assertIn('mode=subtract',w[x+2,y,z])

    def test_invalid_cycles_and_masks(self):
        for masks in ((1,2,1),(1,-1),(True,0),(2,1)):
            with self.assertRaises(ValueError):
                GrayProgram.compile(masks,1)
        with self.assertRaises(ValueError):
            GrayBank([Counter({(0,1,44):1})],[0]*4)
        bank = GrayBank([Counter({(0,1,44):1})],[1,0,1,1])
        for calls in ([0,43,87,129],[0,32,64,96],list(range(0,512,64))):
            with self.assertRaises(ValueError):
                bank.required(calls)


class AlignmentTests(unittest.TestCase):
    def test_clock_across_silent_addresses(self):
        from miaunoteblock.fractal.logic.aligned_gray import clock_candidates
        links = Counter({(0,1536,2,40):3,(2,258,2,41):1})
        self.assertIn((64,0,4),list(clock_candidates(links,1984)))
        self.assertNotIn(64,[p for p,_,_ in clock_candidates(links,2048)])
        self.assertEqual(list(clock_candidates({},1984)),[])
        self.assertEqual(list(clock_candidates({(1,44,2,40):1},47)),[(43,1,0)])

    def test_pack_preserves_cutoff_and_alignment(self):
        from miaunoteblock.fractal.logic.phase_lr import compact_aligned
        from unittest.mock import patch
        g = [(Counter({(0,2,40):1}),[0,16]),
             (Counter({(32,2,40):1,(48,2,41):1}),[0])]
        h = [(Counter({(16,2,40):1}),[0,16]),
             (Counter({(0,2,40):1,(48,2,41):1}),[0])]
        e = Counter({(16,32,2,40):1})
        detail = dict(alignment={},retarget=dict(last_fork=45),new_calls=[0,16])
        with patch('miaunoteblock.fractal.logic.phase_lr.joint_allocation',side_effect=[h,g]) as solve:
            (group,info), = compact_aligned(expand(g),g,detail,e)
        self.assertEqual(expand(group),expand(g))
        self.assertEqual(info['retarget']['matched'],1)
        self.assertEqual(info['alignment']['after'],1)
        self.assertTrue(all(call.kwargs['taper']=={1:45} for call in solve.call_args_list))

    def test_retarget_uses_residual_links_and_restores_old_calls(self):
        try:
            import highspy
        except ImportError:
            self.skipTest('optional HiGHS')
        from miaunoteblock.fractal.logic.aligned_lr import retarget_trials
        parts = [(Counter({(0,2,40):1}),[0,16]),
                 (Counter({(30,2,42):1,(54,2,42):1,(60,2,42):1,(84,2,42):1,
                           (90,2,44):1}),[0])]
        links = Counter({(30,54,2,42):1,(60,84,2,42):1})
        score = expand(parts)
        detail = dict(new_calls=[0,16])
        self.assertFalse(list(retarget_trials(score,parts,detail,{})))
        (trial,info), = retarget_trials(score,parts,detail,links)
        self.assertEqual(info['new_calls'],[0,24])
        self.assertEqual(info['retarget']['old_calls'],[0,16])
        self.assertEqual(used_links(trial,links),links)
        self.assertEqual(sum(b.total() for b,_ in trial),5)
        self.assertEqual(expand(trial),score)

    def test_reopen_join_extends_wired_voice(self):
        try:
            import highspy
        except ImportError:
            self.skipTest('optional HiGHS')
        from miaunoteblock.fractal.logic.aligned_lr import reopen_trials
        parts = [(Counter({(0,2,40):1}),[0,10]),
                 (Counter({(20,2,42):1,(30,2,42):1,(31,2,44):1}),[0])]
        score = expand(parts)
        links = Counter({(20,30,2,42):1})
        trials = list(reopen_trials(score,parts,{},links))
        self.assertEqual(len(trials),1)
        group,info = trials[0]
        self.assertEqual(info['reopen'],'diodes')
        self.assertEqual(expand(group),score)
        self.assertEqual(used_links(group,links),links)
        self.assertEqual(sum(b.total() for b,_ in group),3)

    @staticmethod
    def song():
        score = Counter()
        for j,mask in enumerate((1,1,2,2,2,3,1,0)):
            score[64*j,2,33] += 1
            for k in range(2):
                if mask>>k&1:
                    score[64*j+2,2,40+k] += 2
        return score

    def test_timing_warp_preserves_ordinal_witnesses(self):
        score = self.song()
        warp = lambda t: t*t+13*t+4
        warped = Counter({(warp(t),i,k):n for (t,i,k),n in score.items()})
        links = edited_links(score)
        self.assertTrue(links)
        self.assertEqual(edited_links(warped),Counter({(warp(a),warp(b),i,k):n
                                                        for (a,b,i,k),n in links.items()}))
        self.assertTrue(all(n<=min(score[a,i,k],score[b,i,k]) for (a,b,i,k),n in links.items()))

    def test_missing_copy_and_unmatched_residue(self):
        score = self.song()
        score[2,2,40] -= 1
        score[2,3,40] += 1
        self.assertIsNone(program_for_links(score,{},64,8))
        parts = program_for_links(score,edited_links(score),64,8)
        bank,calls = parts[0]
        self.assertEqual(bank.expand(calls)+expand(parts[1:]),score)
        self.assertEqual(parts[1][0][2,3,40],1)

    def test_reject_cost_regression(self):
        score = self.song()
        candidate = refine_gray(score,None,[])
        rank,world,meta = candidate
        self.assertEqual(rank[0],5)
        self.assertEqual(sum('note_block[' in s for s in world.values()),5)
        self.assertTrue(meta['gray_drives_music'])
        for index in (0,1,2,4):
            ceiling = list(rank)
            ceiling[index] -= 1
            prior = (tuple(ceiling),{}, {})
            self.assertIs(refine_gray(score,prior,[]),prior)

    def test_alignment_selects_actual_pair(self):
        try:
            import highspy
        except ImportError:
            self.skipTest('optional HiGHS')
        pair = Counter({(0,2,40):1,(10,2,42):1})
        single = Counter({(20,2,40):1,(0,2,46):1})
        parts = [(pair,[0,10]),(single,[0])]
        score = expand(parts)
        links = Counter({(10,20,2,40):1})
        trial = joint_allocation(score,parts,aligned=links)
        self.assertEqual(expand(trial),score)
        self.assertEqual(used_links(parts,links),{})
        self.assertEqual(used_links(trial,links),links)
        self.assertEqual(len(list(connected_changes(parts,trial))),1)
        self.assertEqual(used_links(trial+trial,links),links)
