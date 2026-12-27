"""Replay dense LR structures serially; use separate output folders."""
from pathlib import Path
import sys,json,hashlib,os
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from simulators.paper_verify import driver
from simulators.paper_verify.structure import load_structure
OUT=Path(os.environ.get('DENSE_FULL_OUT','cache/out/dense_full/v2'))
PROPERTIES=driver.SERVER_PROPERTIES
driver.JVM_FLAGS=['-Xms512M','-Xmx4G','-XX:+UseG1GC','-Djava.awt.headless=true']

def replay(schem,meta,origin,mode,out):
    interval=2*meta['ticks']+400;out.mkdir(parents=True,exist_ok=False)
    source=Path(meta['song'])
    if not source.is_absolute() and not source.exists():
        source=Path(__file__).resolve().parents[1]/source
    params=dict(origin=origin,interval=interval,mode=mode,lever=meta['meta']['lever'],sha256=hashlib.sha256(schem.read_bytes()).hexdigest())
    (out/'params.json').write_text(json.dumps(params));driver.print_sound_report=lambda *a:None
    result=driver.SERVER/'result.json';before=result.stat().st_mtime_ns if result.exists() else None
    driver.SERVER_PROPERTIES=PROPERTIES.replace('level-name=verify',f'level-name=dense_{origin[0]}\nserver-ip=127.0.0.1')
    driver.main(['--schem',str(schem),'--no-clear','--origin',','.join(map(str,origin)),'--lever-repeat','2','--lever-interval',str(interval),'--max-ticks',str(2*interval+20),'--timeout','900','--paste-mode',mode,'--lever='+','.join(map(str,params['lever'])),'--sound-lead-gt',str(meta['meta']['sound_lead_gt']),'--nbs',str(source),'--native-ticks'])
    if result.stat().st_mtime_ns==before:raise RuntimeError('stale result')
    raw=result.read_bytes();(out/'trace.json').write_bytes(raw);data=json.loads(raw)
    print(out,data['start_tick'],len(data['notes']),flush=True)

if __name__=='__main__':
    x=int(sys.argv[1]);folder=Path(os.environ.get('DENSE_FULL_INPUT','examples'))
    for f in sorted(folder.glob('*_denseLR.schem')):
        d=json.loads(f.with_suffix('.json').read_text(encoding='utf-8-sig'));load_structure(str(f))
        for mode in ('silent','worldedit'):
            replay(f,d,[x,64,2048],mode,OUT/f.stem/mode);x+=2304
