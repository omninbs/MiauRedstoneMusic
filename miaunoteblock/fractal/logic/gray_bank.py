"""A finite copper clock, programmable Gray product terms and wired OR returns."""
from dataclasses import dataclass

from .branch_bank import BranchBank, clock_period
from .compact_main import build_main
from .dense_score import compact_tracks
from .gray_program import GrayProgram
from .lr_clock import trunk
from .physical import STONE, _bulb, _comp, _put, _rep, _support, ripple
from .tree_select import _ramp


def _subtract(side):
    return _comp(side).replace('mode=compare','mode=subtract')


def _literal(w, x, d, bit, bits, value):
    """Drive the side of a subtract gate high exactly on a bit mismatch.

    The dark ripple chain exposes the complements of the current ordinal.
    For interior Gray bits A and B are consecutive carries. A & ~B rises
    at ordinal 2**bit, then every 2**(bit+1) launches. Toggle a T cell there.
    """
    def put(u,v,state):
        _put(w,(u,0,-v),state)

    x -= 1  # final repeater retains its output even on a silent paste
    top = bit==bits-1
    count = max(bit,1)
    start = x-4-2*(count-1)
    for u in range(5,start):
        put(u,d+3,_rep('west') if u%2 else STONE)
    chain = [(start+2*j,0,-d-3) for j in range(count)]
    if top or bit==-1:
        # XOR of all reflected Gray bits equals ordinal parity. A single
        # bulb on the clock gives that signal without two product arms.
        if bit==-1:
            chain.clear()
            put(x-4,d+3,STONE)
        lit = not value
        put(x-3,d+3,_rep('west') if bit==-1 else _comp('west'))
        put(x-2,d+3,STONE)
        put(x-2,d+2,_rep('north'))
        put(x-2,d+1,STONE)
        put(x-2,d,_bulb(lit))
    else:
        if bit==0:
            # A is the pulse itself. B flips at every pulse, so only
            # even-numbered pulses can reach the low Gray toggle.
            chain.clear()
            put(x-4,d+3,STONE)
            put(x-4,d+2,_rep('north'))
            put(x-3,d+3,_rep('west'))
        else:
            put(x-3,d+3,_comp('west'))
        chain.append((x-4,0,-d-1))
        lit = bool(value)
        put(x-2,d+3,STONE)
        put(x-2,d+2,_rep('north',2))
        put(x-3,d+1,_comp('west'))
        put(x-2,d+1,_subtract('north'))
        put(x-2,d,_bulb(lit))
    if chain:
        for p,state in ripple(chain,(1<<len(chain))-1).items():
            _put(w,p,state)
    put(x-1,d,_comp('west',lit))
    diode = _rep('west')
    put(x,d,diode.replace('powered=false','powered=true') if lit else diode)
    return (x-1,0,-d)


@dataclass(init=False)
class GrayBank(BranchBank):
    """One physical voice per output. Masks are in chronological order."""

    def __init__(self, voices, masks, *, cascade=False, fork=False):
        super().__init__(tuple(voices),clock=True,gray=True)
        masks = tuple(masks)
        if len(masks) not in (4,8,16,32):
            raise ValueError('unsupported physical Gray cycle')
        self.program = GrayProgram.compile(masks,len(self.voices))
        if any(not terms for terms in self.program.terms) or not all(self.voices):
            raise ValueError('remove unused Gray outputs before routing')
        self.flow = (list(self.program.cascades()) if cascade else
                     [(i,list(range(len(terms))),None) for i,terms in enumerate(self.program.terms)])
        self.fork = self.program.fork() if fork else None
        if self.fork:
            first,second,_,_ = self.fork
            self.flow = [(i,list(range(len(self.program.terms[i]))),None)
                         for i in [first,second]+[j for j in range(len(self.voices))
                                                 if j not in (first,second)]]

    def _tests(self,mask,value):
        shift = self.program.hold.bit_length()-1
        return [(j+shift,(value>>j)&1) for j in range(mask.bit_length()) if mask>>j&1]

    def _split(self):
        first,_,common,value = self.fork
        private = self.program.terms[first][0][0]^common
        start = 2+6*private.bit_count()
        split = start+4+6*(common.bit_count()-1)
        return start,split,self._tests(common,value)

    def split(self,calls):
        if clock_period(calls) is None:
            raise ValueError('Gray clock needs a supported complete cycle')
        return self.program.groups(calls)

    def plan(self,calls):
        # Leave one input diode before the longest *used* ripple.
        top = max(mask.bit_length()-1 for terms in self.program.terms for mask,_ in terms)
        x = 9+2*max(1,top+self.program.hold.bit_length()-1)
        cursor = 2
        groups = self.split(calls)
        for i,order,source in self.flow:
            tracks = compact_tracks(self.voices[i])
            rows = []
            for index,term in enumerate(order):
                mask,value = self.program.terms[i][term]
                if not index and source is not None:
                    parent,last = source
                    inherited,required = self.program.terms[parent][last]
                    if mask&inherited!=inherited or value&inherited!=required:
                        raise ValueError('incompatible Gray cascade')
                    mask ^= inherited
                if self.fork and i in self.fork[:2]:
                    mask ^= self.fork[2]
                tests = self._tests(mask,value)
                if self.fork and i==self.fork[0]:
                    start,split,_ = self._split()
                    # Return via x+2 to the south-facing private gates.
                    # Two lateral diodes, plus half the distance in ticks.
                    arrival = 3+split//2+(x-5+6)+2+(split-cursor)//2+1+3
                    yield x,[(start-2,cursor,tests)],tracks,groups[i],arrival
                    cursor = split+2+6*(len(tracks)-1)
                    break
                end = cursor+4+6*max(0,len(tests)-1)
                rows.append((cursor,end,tests))
                # Last literal taps the trunk at end+2. The next free
                # isolated tap is end+4, including the OR return diode.
                cursor = end+4
            if self.fork and i==self.fork[0]:
                continue
            # 3 rt to the clock split, 1 per two northbound steps, a
            # delayed sample, one OR diode and the glass ramp.
            arrival = 3+end//2+(x-5+6)+1+3
            yield x,rows,tracks,groups[i],arrival
            cursor += 2+6*(len(tracks)-1)

    def required(self,calls):
        return max(0,max(arrival+3*(j//2)+2-row[0][0]
                         for _,_,tracks,_,arrival in self.plan(calls)
                         for j,row in enumerate(tracks)))

    def _decode(self,calls,layout,*,align=False):
        """Build through the OR posts. Optionally synchronize all posts."""
        bits = len(calls).bit_length()-1
        local = {}
        trunk(local,0,pulse_train=(bits,clock_period(calls)))
        w = {(0,0,0):STONE}
        for (u,h,z),state in local.items():
            if z>=24 and u>=-1:
                _put(w,(u+2,h,z-24),state)

        def put(u,d,state):
            _put(w,(u,0,-d),state)

        readers,gates,literals,chains = [],[],[],[]
        for d in range(1,layout[-1][1][-1][1]+3):
            put(4,d,STONE if d%2==0 else _rep('south'))
        def sample(x,a,end):
            if align:
                # Compensate for depth before splitting the unconditional
                # strike from the conditional mute. All terms in a row
                # traverse the same combined trunk and OR distance.
                ticks = x+1+(layout[-1][1][-1][1]-end)//2
                if not x-5<=ticks<=min(4*(x-5),clock_period(calls)-7):
                    raise ValueError('aligned Gray sample exceeds clock margin')
                count = max((ticks+3)//4,(x-3)//2)
                gaps = x-5-count
                for u in range(5,x):
                    if u%2==0 and gaps:
                        put(u,a,STONE)
                        gaps -= 1
                    else:
                        count -= 1
                        wait = min(4,ticks-count)
                        put(u,a,_rep('west',wait))
                        ticks -= wait
                put(x,a,STONE)
                return
            ticks = x-5+6-1
            for u in range(5,x,2):
                wait = min(4,ticks-(x-u-2)//2)
                put(u,a,_rep('west',wait))
                put(u+1,a,STONE if u+1<x-1 else _rep('west'))
                ticks -= wait
            if ticks:
                raise ValueError('Gray sample delay does not fit')
            put(x,a,STONE)

        def product(x,a,b,tests,owner,term):
            step = 1 if b>a else -1
            facing = 'south' if step==1 else 'north'
            for d in range(a+step,b+step,step):
                if d%2==0:
                    put(x,d,STONE)
                elif tests and abs(d-a)%6==3:
                    bit,value = tests[(abs(d-a)-3)//6]
                    if bit==-1 and self.program.hold>1:
                        # The low binary bit of the held address is a
                        # carry of the launch counter, before Gray encoding.
                        shift = self.program.hold.bit_length()-1
                        readers.append(_literal(w,x,d,shift,shift+1,value))
                    else:
                        readers.append(_literal(w,x,d,bit,bits,value))
                    literals.append((owner,term,bit,value))
                    gates.append((x,0,-d))
                    put(x,d,_subtract(facing))
                else:
                    put(x,d,_rep(facing))

        previous_end = None
        for (voice_id,order,source),(x,rows,tracks,starts,arrival) in zip(self.flow,layout):
            end = rows[-1][1]
            for d in range(rows[0][1],end+1):
                put(x+2,d,STONE if d%2==0 else _rep('south'))
            for term,(a,b,tests) in zip(order,rows):
                if self.fork and voice_id==self.fork[0]:
                    start,split,common = self._split()
                    sample(x,start,end)
                    product(x,start,split,common,voice_id,term)
                    put(x+1,split,_rep('west'))
                    for d in range(a,split+1):
                        put(x+2,d,STONE if d%2==0 else _rep('north'))
                    put(x+1,a,_rep('east'))
                    put(x,a,STONE)
                elif self.fork and voice_id==self.fork[1]:
                    for d in range(self._split()[1]+1,a+1):
                        put(x,d,STONE if d%2==0 else _rep('south'))
                elif term==order[0] and source is not None:
                    if previous_end is None:
                        raise ValueError('no upstream Gray product')
                    # Continue the last product BEFORE its OR diode. The
                    # unmasked clock still drives every downstream reader.
                    for d in range(previous_end+1,a+1):
                        put(x,d,STONE if d%2==0 else _rep('south'))
                    chains.append((*source,voice_id,term))
                else:
                    sample(x,a,end)
                product(x,a,b,tests,voice_id,term)
                put(x+1,b,_rep('west'))
            previous_end = end
        return w,dict(layout='gray_program',gray_readers=readers,gray_cascades=chains,
            gates=gates,gray_literals=literals,gray_fork=self.fork,feedback=[(17,0,8)],
            clock_period=clock_period(calls),clock_cycles=len(calls),**self.program.metadata())

    def emit(self,calls,delay,width):
        layout = list(self.plan(calls))
        w,info = self._decode(calls,layout)
        sites = [[] for _ in layout]
        voices = [None]*len(layout)
        outputs = [None]*len(layout)
        for (voice_id,_,_),(x,rows,tracks,starts,arrival) in zip(self.flow,layout):
            end = rows[-1][1]
            _ramp(w,-end,4,x+10)
            outputs[voice_id] = (x+9,4,-end)
            shift = max(0,arrival-delay)
            adjusted = [[(t-shift,chord) for t,chord in row] for row in tracks]
            raw = []
            bank,_,_ = build_main(self.voices[voice_id],width,delay-arrival+shift,sites=raw,
                                    tracks=adjusted,layer_pitch=3,tight_fan=True)
            for (u,h,z),state in bank.items():
                _put(w,(x+10+u,h+4,z-end),state)
            for u,h,z,(t,) in raw:
                sites[voice_id].append((x+10+u,h+4,z-end,[t+shift+s for s in starts]))
            voices[voice_id] = dict(calls=starts,boxes=len(raw),arrival=arrival)
        points = [p for group in sites for p in group]
        return _support(w),points,dict(info,outputs=outputs,voices=voices)
