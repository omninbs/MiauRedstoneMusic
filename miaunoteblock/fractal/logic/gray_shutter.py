"""Simultaneous attacks with Gray-decoded, self-releasing piston mutes."""
from .branch_bank import BranchBank
from .gray_bank import GrayBank
from .gray_program import GrayProgram
from .loop import _dust
from .physical import STONE, _note, _put, _rep, _support
from .shutter import shutter


class GrayShutterBank(BranchBank):
    """Decode silence on a tapped copy of the unconditional sample pulse."""

    def __init__(self,voices,masks):
        super().__init__(tuple(voices),clock=True,gray=True)
        self.sound = GrayProgram.compile(masks,len(voices))
        self.fixed = []
        self.controlled = []
        for j,v in enumerate(voices):
            if not v or any(t for t,i,k in v):
                raise ValueError('requires simultaneous attacks')
            if all(m>>j&1 for m in masks):
                self.fixed.extend(v.elements())
            elif v.total()==1 and any(m>>j&1 for m in masks):
                self.controlled.append(j)
            else:
                raise ValueError('requires one note per controlled output')
        if not self.controlled or len(self.fixed)>2*len(self.controlled):
            raise ValueError('insufficient common strike ports')
        mute = [sum(1<<i for i,j in enumerate(self.controlled) if not m>>j&1)
                for m in masks]
        self.decoder = GrayBank([voices[j] for j in self.controlled],mute)

    def split(self,calls):
        return self.sound.groups(calls)

    def plan(self,calls):
        rows = []
        saved = 0
        hold = self.decoder.program.hold
        alternating = [[t for j,t in enumerate(calls) if j//hold%2==v] for v in (0,1)]
        for x,products,tracks,silent,arrival in self.decoder.plan(calls):
            shifted = [(a-saved,b-saved,tests) for a,b,tests in products]
            if len(products)>1 and silent in alternating:
                # -1 denotes parity of the Gray address, including its hold.
                start = shifted[0][0]
                saved += shifted[-1][1]-start-4
                shifted = [(start,start+4,[(-1,int(silent[0]!=calls[0]))])]
            rows.append((x,shifted,tracks,silent,arrival))
        end = rows[-1][1][-1][1]
        spread = (end-rows[0][1][-1][1])//2
        x = rows[0][0]
        while x+1+spread>4*(x-5):
            x += 2
        return [(x,*row[1:]) for row in rows]

    def required(self,calls):
        x,rows,*_ = self.plan(calls)[-1]
        return 3+rows[-1][1]//2+x+1+7

    def emit(self,calls,delay,width):
        if delay!=self.required(calls):
            raise ValueError('shutter bank needs an isolated timing budget')
        layout = self.plan(calls)
        w,info = self.decoder._decode(calls,layout,align=True)
        groups = self.split(calls)
        sites,muted,pistons,outputs,extra = [],[],[],[],[]
        for j,(x,rows,_,silent,_) in zip(self.controlled,layout):
            start,end = rows[0][0],rows[-1][1]
            # A 4 rt diode drives the piston through raised dust.
            # The unconditional strike arrives 2 rt into the mute pulse.
            outputs.append((x+3,0,-end))
            _put(w,outputs[-1],_rep('west',4))
            _put(w,(x+4,0,-end),STONE)
            _put(w,(x+4,1,-end),_dust(west='side',east='side'))
            p = x+6,0,-end
            _,i,k = next(iter(self.voices[j]))
            _note(w,p,(i,k))
            pistons.append(shutter(w,p,(-1,0,0)))
            sites.append((*p,groups[j]))
            muted.append((*p,silent))
            launch = (_rep('west',4),STONE,_rep('west'),STONE,_rep('west'),_rep('west'),STONE)
            for u,state in enumerate(launch,1):
                _put(w,(x+u,0,-start),state)
            for d in range(start+1,end+1):
                _put(w,(x+7,0,-d),_rep('south') if d%2 else STONE)
            extra.extend(((x+8,0,-end),(x+7,0,-end-1)))
        for p,(_,i,k) in zip(extra,self.fixed):
            _note(w,p,(i,k))
            sites.append((*p,list(calls)))
        info.update(layout='gray_shutter',outputs=outputs,pistons=pistons,muted=muted,
                    reach=[1]*len(pistons),controlled=self.controlled,
                    voices=[dict(calls=g,boxes=v.total()) for g,v in zip(groups,self.voices)])
        return _support(w),sites,info
