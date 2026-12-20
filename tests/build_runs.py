from build_tail import samples,driver,main,load,save_schem,json,Path,select_decks,pynbs,Counter
import sys,math,zipfile,hashlib


def check(m,raw):
    attacks={n.tick for n in raw.notes}
    rows=[]
    for mod in m['modules']:
        gap=mod['gap']
        sites=[(x,ts) for x,y,z,ts in m['sites'] if y==mod['y'] and abs(z-mod['z'])<=1]
        ticks=sorted({ts[0] for x,ts in sites if len(ts)==2})
        lo,hi=ticks[0],ticks[-1]
        skipped=[t for t in range(lo,hi+1) if (t in attacks or t+gap in attacks) and t not in ticks]
        outside=[ts[0] for x,ts in sites if len(ts)==1 and not lo<=ts[0]<=hi]
        assert all(ts==[ts[0],ts[0]+gap] for x,ts in sites if len(ts)==2)
        rows.append(dict(start=lo,end=hi,gap=gap,columns=len(ticks),skipped=skipped,outside=outside,max_step=max((b-a for a,b in zip(ticks,ticks[1:])),default=0)))
    return rows


def build(p):
    args=[];audit={}
    for name,src in samples():
        if src.stat().st_size>90000: raise ValueError(name)
        raw=pynbs.read(str(src))
        if len(raw.notes)>5500 or max(Counter(n.tick for n in raw.notes).values())>20: raise ValueError(name)
        w,m=select_decks(str(src));assert m['radius']<46
        old=json.loads((p.parent/'phrase'/f'Phrase_{name}.json').read_bytes())
        rows=check(m,raw);audit[name]=dict(before=check(old,raw),after=rows)
        assert rows and all(not r['skipped'] and not r['outside'] and r['columns']>=4 and r['max_step']<=8 for r in rows), (name,rows)
        print(name,len(w),math.prod(m['size']),len(m['sites']),[r['columns'] for r in rows],flush=True)
        f=p/f'Runs_{name}.json';save_schem(w,str(f.with_suffix('.schem')));f.write_text(json.dumps(m),'utf8');load(f);args+=['--sample',str(f)]
    (p/'audit.json').write_text(json.dumps(audit,indent=2),'utf8')
    return args


def archive(p,origin):
    reports=[p.parent/'lr6'/f'summary_{mode}_{origin+i*320}.json' for i,mode in enumerate(('worldedit','silent'))]
    audit=json.loads((p/'audit.json').read_bytes())
    for key in ('before','after'):
        a=[r for v in audit.values() for r in v[key]]
        print(key,len(a),sum(bool(r['skipped']) for r in a),sum(len(r['skipped']) for r in a),sum(len(r['outside']) for r in a),min(r['columns'] for r in a))
    with zipfile.ZipFile(p/'MiauRuns.zip','w',zipfile.ZIP_DEFLATED) as z:
        z.write(p/'audit.json','audit.json')
        for name in audit:
            f=p/f'Runs_{name}.json';m=json.loads(f.read_bytes());g=f.with_suffix('.schem');sha=hashlib.sha256(g.read_bytes()).hexdigest()
            for r in reports:
                v=json.loads(r.read_bytes())[f.stem];assert v['passed'] and v['sha256']==sha and all(c['passed'] for c in v['checks'].values())
            m.pop('source');z.write(g,g.name);z.writestr(f.stem+'_map.json',json.dumps(m))
        for r in reports:
            d=json.loads(r.read_bytes())
            for v in d.values():v.pop('source')
            z.writestr(r.name,json.dumps(d,indent=2))
    with zipfile.ZipFile(p/'MiauRuns.zip') as z:assert len(z.namelist())==17 and z.testzip() is None


if __name__=='__main__':
    p=Path('cache/out/runs');p.mkdir(exist_ok=True,parents=True)
    args=build(p)
    if len(sys.argv)>1:
        origin=int(sys.argv[1]);d=driver;b=d.SERVER.parent/'feed_server';d.SERVER=b;d.PLUGIN_DIR=b/'plugins/PaperVerify';d.PLUGIN_JAR=b/'plugins/PaperVerify.jar';d.SERVER_PROPERTIES+='server-ip=127.0.0.1\n';d.JVM_FLAGS=['-Xms512M','-Xmx2G','-XX:+UseG1GC','-Djava.awt.headless=true']
        for i,mode in enumerate(('worldedit','silent')):
            if main([str(origin+320*i),mode,*args]):sys.exit(1)
        archive(p,origin)
