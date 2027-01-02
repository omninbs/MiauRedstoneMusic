"""A resettable copper pulse source and a tree of real prefix selectors."""
from collections import Counter
from dataclasses import dataclass

from .compact_main import build_main
from .dense_score import compact_tracks
from .lr_clock import trunk
from .gray_program import GrayProgram
from .physical import _bulb, _comp, _put, _rep, _support, ripple, STONE
from .tree_select import _ramp


def clock_period(calls):
    if len(calls) not in (4,8,16,32):
        return None
    period = calls[1]
    if 43 <= period <= 150 and list(calls) == [j*period for j in range(len(calls))]:
        return period


def coalesce(modules):
    """Convert compatible calls to a shared resettable counter and real gates."""
    pending = list(modules)
    while pending:
        voice,starts = pending.pop(0)
        if clock_period(starts) is None:
            yield voice,starts
            continue
        voices = [voice]
        selectors = []
        calls = starts
        while len(calls)>=4:
            choices = [('prefix',calls[:len(calls)//2]),('alternate',calls[::2])]
            match = next(((j,kind) for kind,pattern in choices
                          for j,(_,other) in enumerate(pending) if list(other)==list(pattern)),None)
            if not match:
                break
            j,kind = match
            v,calls = pending.pop(j)
            selectors.append(kind)
            voices.append(v)
        yield BranchBank(tuple(voices),tuple(selectors),True),starts


@dataclass
class BranchBank:
    # Each child receives the first half of its parent's pulses, or every
    # other one. Its timeline may be longer than the interval between calls.
    voices: tuple
    selectors: tuple = ()
    clock: bool = False
    spare_slots: bool = False
    gray: bool = False
    shared_pickup: bool = False
    outer_root: bool = False
    overhang: int = 0
    shared_deck: int = 0
    align_returns: bool = False

    def total(self):
        return sum(v.total() for v in self.voices)

    def split(self, calls):
        if not self.voices or len(self.voices)!=len(self.selectors)+1:
            raise ValueError('branch shape')
        parts = [calls]
        for kind in self.selectors:
            prev = parts[-1]
            if len(prev)<2 or len(prev)%2 or kind not in ('prefix','alternate','odd'):
                raise ValueError('selector cannot return to initial state')
            if kind=='prefix':
                if len(prev) & (len(prev)-1):
                    raise ValueError('binary prefix needs a complete counter cycle')
                parts.append(prev[:len(prev)//2])
            else:
                parts.append(prev[int(kind=='odd')::2])
        if self.gray and self.selectors[:2]==('prefix','prefix'):
            program = self.address_program(calls)
            parts[:3] = program.groups(calls)
        return parts

    @staticmethod
    def address_program(calls):
        n = len(calls)
        masks = [1 | (2 if i<n//2 else 0) | (4 if i<n//4 else 0) for i in range(n)]
        return GrayProgram.compile(masks,3)

    def expand(self, calls):
        score = Counter()
        for voice, starts in zip(self.voices, self.split(calls)):
            for (t,i,k), n in voice.items():
                for u in starts:
                    score[t+u,i,k] += n
        return score

    def layout(self, calls):
        groups = self.split(calls)
        x,z,t = (4,-2,4) if self.clock else (0,0,0)
        rows = [compact_tracks(v) for v in self.voices]
        if any(not group for group in rows):
            raise ValueError('empty music rail')
        for j, tracks in enumerate(rows):
            bits = 0
            spacing = 0
            if j<len(self.selectors):
                bits = len(groups[j]).bit_length()-1 if self.selectors[j]=='prefix' else 1
                outward = self.outer_root and not j and len(tracks)==1
                spacing = max(2*bits,6*((len(tracks)+1)//2+len(rows[j+1])//2)+2-4*outward)
                t += 3
                x += 2
            yield x,z,t+3,tracks,groups[j],bits,spacing
            z -= spacing
            if bits:
                t += 2*bits-1 + (spacing-2*bits)//2

    def required(self, calls):
        return max(0,max(arrival + 3*(j//2)+2 - row[0][0]
                         for _,_,arrival,rows,*_ in self.layout(calls)
                         for j,row in enumerate(rows)))

    def emit(self, calls, delay, width):
        w = {(0,0,0):STONE}
        points, gates, bulbs, outputs, voices = [],[],[],[],[]
        readers, deck_outputs = [], []
        if self.gray and (not self.clock or len(calls)<8 or
                          self.selectors[:2]!=('prefix','prefix')):
            raise ValueError('Gray dispatch needs two prefix gates on a finite clock')
        stop = []
        period = clock_period(calls) if self.clock else None
        if self.clock:
            if period is None:
                raise ValueError('invalid finite clock')
            local = {}
            bits = len(calls).bit_length()-1
            trunk(local,0,pulse_train=(bits,period))
            for (x,y,z),state in local.items():
                if z>=24 and x>=-1:
                    _put(w,(x+2,y,z-24),state)
            bulbs.extend((5+2*i,0,2) for i in range(bits))
            stop.append((17,0,8))
            _put(w,(4,0,-1),_rep('south'))
            _put(w,(4,0,-2),STONE)
        for j,(x,z,arrival,tracks,starts,bits,span) in enumerate(self.layout(calls)):
            if bits:
                _put(w,(x-1,0,z),_rep('west',3))
                _put(w,(x,0,z),STONE)
                chain = [(x-2,0,z-1-2*k) for k in range(bits)]
                # Down-count from 0 with the MSB inverted. Its comparator is
                # dark for the first half cycle, then inhibits the music rail.
                initial = (1<<bits)-1 if self.selectors[j]=='odd' else (1<<(bits-1))-1
                q = z-2*bits+1
                if self.gray and j==1:
                    # Clock BOTH address bits from the unmasked pulse train.
                    # The second MSB is a quarter cycle ahead. Sampling after
                    # carry gives 00,01,11,10, each held for N/4 calls.
                    # Select a falling carry with A AND NOT B (A feeds B).
                    # A pre-lit middle carry can toggle the destination when
                    # pasted with updates. This divider starts entirely dark.
                    start = q+2*(bits-1)
                    _put(w,(3,0,-2),_rep('east'))
                    for v in range(-2,start-1,-1):
                        solid = v==-2 or (v<-3 and v%2)
                        _put(w,(2,0,v),STONE if solid else _rep('south'))
                    chain = [(3,0,v) for v in range(start,q+1,-2)]+[(5,0,q+2)]
                    initial = (1<<bits)-1
                    _put(w,(3,0,q+1),_comp('south'))
                    _put(w,(3,0,q),STONE)
                    _put(w,(4,0,q),_rep('west',2))
                    _put(w,(5,0,q+1),_comp('south'))
                    _put(w,(5,0,q),_comp('west').replace('mode=compare','mode=subtract'))
                for p,state in ripple(chain,initial).items():
                    _put(w,p,state)
                if self.gray and j==1:
                    chain.append((6,0,q))
                    _put(w,chain[-1],_bulb(False))
                bulbs.extend(chain)
                _put(w,(x-1,0,q),_comp('west','lit=true' in w[chain[-1]]))
                if self.gray and j<2:
                    readers.append((x-1,0,q))
                for u in range(z-1,q,-1):
                    _put(w,(x,0,u),_rep('south'))
                gate = x,0,q
                _put(w,gate,_comp('south').replace('mode=compare','mode=subtract'))
                gates.append(gate)
                for u in range(2*bits,span+1):
                    _put(w,(x,0,z-u),STONE if u%2==0 else _rep('south'))
            _ramp(w,z,4,x+8)
            outputs.append((x+7,4,z))
            raw = []
            shift = max(0,arrival-delay)
            adjusted = [[(t-shift,chord) for t,chord in row] for row in tracks]
            bank,_,info = build_main(self.voices[j],width,delay-arrival+shift,sites=raw,
                                     layer_pitch=3,tracks=adjusted,tight_fan=True,
                                     spare_slots=self.spare_slots,shared_pickup=self.shared_pickup,
                                     overhang=self.overhang+(2 if j and self.align_returns else 0),
                                     shared_deck=bool(self.shared_deck and len(tracks)>=self.shared_deck))
            if self.outer_root and not j and len(tracks)==1:
                from .tree_select import _mirror
                bank = {(u,h,-v):_mirror(state) for (u,h,v),state in bank.items()}
                raw = [(u,h,-v,times) for u,h,v,times in raw]
            for (u,h,v),state in bank.items():
                _put(w,(x+8+u,h+4,z+v),state)
            for u,h,v,(tick,) in raw:
                points.append((x+8+u,h+4,z+v,[tick+shift+a for a in starts]))
            voices.append(dict(calls=starts,arrival=arrival,boxes=len(raw),blocks=len(bank),
                               sand_moves=info['sand_moves']))
            if 'shared_rt' in info:
                voices[-1].update(shared_rt=info['shared_rt'],pickup_boxes=info['pickup_boxes'])
            if 'shared_rows' in info:
                voices[-1]['shared_rows'] = info['shared_rows']
                u,h,v = info['deck_tap']
                voices[-1]['deck_index'] = len(deck_outputs)
                deck_outputs.append((x+7+u,h+4,z+v))
        if not self.clock:
            # Grow away from the incoming fold or tap lines.
            from .tree_select import _mirror
            w = {(x,y,-z):_mirror(s) for (x,y,z),s in w.items()}
            points = [(x,y,-z,t) for x,y,z,t in points]
            for group in (gates,bulbs,outputs,deck_outputs):
                group[:] = [(x,y,-z) for x,y,z in group]
        address = dict(gray_readers=readers,**self.address_program(calls).metadata()) if self.gray else {}
        if deck_outputs:
            address['deck_outputs'] = deck_outputs
        return _support(w),points,dict(layout='copper_tree',selectors=self.selectors,**address,
            clock_period=period,clock_cycles=len(calls) if period else 0,
            gates=gates,bulbs=bulbs,outputs=outputs,feedback=stop,voices=voices)
