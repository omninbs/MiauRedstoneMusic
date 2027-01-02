"""Compare complete LR banks including their physical four-call replay timers."""
from collections import Counter
from pathlib import Path
import sys

from paper_lr_banks import driver,capture,experiment
from miaunoteblock.fractal.logic.alternating_bank import AlternatingBank
from miaunoteblock.fractal.logic.shutter import ShutterBank,inventory
from miaunoteblock.fractal.logic.multi_lr import place
from miaunoteblock.fractal.render import save_schem


class LongReach(ShutterBank):
    def emit(self,starts,delay):
        return next(c for c in self.layouts(starts,delay) if c[2]['reach']==[2,2])


def fixture(kind):
    common = Counter((t,6,35+j) for j,t in enumerate([8,12,16,20,24]))
    bank = kind(common,Counter({(12,6,46):1}),Counter({(16,6,48):1}))
    starts = [0,36,72,108]
    score = bank.expand(starts)
    world,meta = place(score,[(bank,starts)],40,2)
    return score,world,meta


def run(folder):
    folder.mkdir(parents=True,exist_ok=False)
    driver.ensure_plugin()
    all_blocks,ports,inputs,stats = {},{},[],{}
    sound,power = Counter(),Counter()
    for i,kind in enumerate((AlternatingBank,ShutterBank,LongReach)):
        name = kind.__name__
        score,w,m = fixture(kind)
        save_schem(w,str(folder/(name+'.schem')))
        info = m['routes'][0]['bank']
        stats[name] = inventory((w,m['sites'],info))
        def shift(p):
            return p[0],p[1],p[2]+i*22
        all_blocks.update({shift(p):s for p,s in w.items()})
        ports[name] = shift(m['lever'])
        by_key = {int(w[x,y,z].split('note=')[1].split(',')[0].split(']')[0])+33:
                  shift((x,y,z)) for x,y,z,_ in m['sites']}
        assert len(by_key)==len(m['sites'])
        for launch in (20,400):
            inputs.append(dict(tick=launch,name=name,state=launch==20))
            start = launch+m['sound_lead_gt']
            for (t,inst,key),n in score.items():
                sound[start+2*t,by_key[key],'FLUTE',key-33] += n
                power[start+2*t,by_key[key]] += n
            for x,y,z,ts in info.get('muted',[]):
                for t in ts:
                    power[start+2*t,shift((x,y,z))] += 1
    raw = capture(folder/'middle',all_blocks,ports,sorted(inputs,key=lambda a:a['tick']),760)
    got = Counter((e['tick'],tuple(e['pos']),e['instrument'],e['note']) for e in raw['events']
                  if e['kind']=='note' and not e.get('cancelled'))
    rising = Counter((e['tick'],tuple(e['pos'])) for e in raw['events']
                     if e['kind']=='redstone' and e['old_current']==0 and e['new_current']>0
                     and 'note_block' in all_blocks[tuple(e['pos'])])
    report = dict(power=power.total(),sounds=sound.total(),muted=power.total()-sound.total(),
                  missing=list((sound-got).items()),extra=list((got-sound).items()),
                  missing_power=list((power-rising).items()),extra_power=list((rising-power).items()),
                  passed=power==rising and sound==got,layouts=stats)
    experiment.dump(folder/'comparison.json',report)
    print(str(report)[:790])
    return int(not report['passed'])


if __name__=='__main__':
    raise SystemExit(run(Path(sys.argv[1])))
