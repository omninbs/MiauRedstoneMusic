"""Independent power and sound oracles for finite chords and moving shutters."""
import sys
from collections import Counter
from pathlib import Path

from paper_lr_banks import capture,driver,experiment
from miaunoteblock.fractal.logic.chord_loop import chord_loop,add_cover
from miaunoteblock.fractal.logic.physical import LEVER,STONE
from miaunoteblock.fractal.render import save_schem


def run(folder,reach=2):
    folder.mkdir(parents=True,exist_ok=False)
    cases = [(1,23),(2,24),(2,25),(4,25),(7,25),(2,31)]
    world,ports,inputs = {},{},[]
    sound,power = Counter(),Counter()
    for i,(n,length) in enumerate(cases):
        w,phases,lead = chord_loop([(6,35+j) for j in range(n)],length)
        assert lead==int(n<=2)
        def pos(p):
            return p[0]+i*17,p[1],p[2]
        w[0,0,-1] = 'minecraft:observer[facing=north,powered=false]'
        w[0,0,-2] = LEVER
        w[0,-1,-2] = STONE
        name = 'start'+str(i)
        ports[name] = pos((0,0,-2))
        if i==5:
            for a,phase in enumerate(phases):
                key = 'cover'+str(a)
                ports[key] = pos(add_cover(w,phase[1],reach=reach))
                for tick,state in [(8,True),(100,False),(169,True),(191,False)]:
                    inputs.append(dict(tick=tick,name=key,state=state))
        world.update({pos(p):s for p,s in w.items()})
        for start in (20,150):
            inputs.append(dict(tick=start,name=name,state=start==20))
            for k in range(length):
                # The input phase precedes the server's first world tick.
                tick = start+1+2*(lead+k)
                for j,p in enumerate(phases[k%2]):
                    power[tick,pos(p)] += 1
                    if i==5 and j==1 and (start==20 or 169<tick<=191):
                        continue
                    sound[tick,pos(p),'FLUTE',j+2] += 1
    driver.ensure_plugin()
    save_schem(world,str(folder/'chords.schem'))
    raw = capture(folder/'chords',world,ports,sorted(inputs,key=lambda a:a['tick']),275)
    got = Counter((e['tick'],tuple(e['pos']),e['instrument'],e['note']) for e in raw['events']
                  if e['kind']=='note' and not e.get('cancelled'))
    rising = Counter((e['tick'],tuple(e['pos'])) for e in raw['events']
                     if e['kind']=='redstone' and e['old_current']==0 and e['new_current']>0
                     and 'note_block' in world[tuple(e['pos'])])
    report = dict(power=power.total(),sounds=sound.total(),muted=power.total()-sound.total(),
                  missing=list((sound-got).items()),extra=list((got-sound).items()),
                  missing_power=list((power-rising).items()),extra_power=list((rising-power).items()),
                  passed=power==rising and sound==got)
    experiment.dump(folder/'comparison.json',report)
    print(str(report)[:400])
    return int(not report['passed'])


if __name__=='__main__':
    raise SystemExit(run(Path(sys.argv[1]),reach=1 if '--head' in sys.argv else 2))
