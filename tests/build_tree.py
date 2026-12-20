from build_tail import driver,main,load,save_schem,json,Path,samples
from test_tree import melody,decompose,compile_tree,Counter
import pynbs, sys

p=Path('cache/out/tree');p.mkdir(exist_ok=True,parents=True)
score=melody()
for t in range(16):
    for a in (400,960): score[a+3*t,2,34+t]+=1
raw=pynbs.new_file();raw.header.tempo=10;raw.header.song_length=1024
raw.layers=[pynbs.Layer(i) for i in range(3)]
raw.notes=[pynbs.Note(t,i,i,k) for t,i,k in sorted(score.elements())]
src=p/'Nested.nbs';raw.save(str(src))
args=[]
for layout in sys.argv[2:] or ['conveyor']:
    w,m=compile_tree(decompose(score,1024,depth=2,siblings=2),layout=layout)
    print(layout,m['size'],len(w),len(m['sites']),m['radius']);assert m['radius']<46
    m.update(source=src.name,tick_rate=20)
    f=p/f'Nested_{layout}.json';save_schem(w,str(f.with_suffix('.schem')));f.write_text(json.dumps(m),'utf8');load(f);args+=['--sample',str(f)]
if len(sys.argv)>1:
    d=driver;b=d.SERVER.parent/'feed_server';d.SERVER=b;d.PLUGIN_DIR=b/'plugins/PaperVerify';d.PLUGIN_JAR=b/'plugins/PaperVerify.jar';d.SERVER_PROPERTIES+='server-ip=127.0.0.1\n';d.JVM_FLAGS=['-Xms512M','-Xmx2G','-XX:+UseG1GC','-Djava.awt.headless=true']
    for i,mode in enumerate(('worldedit','silent')):
        if main([str(int(sys.argv[1])+320*i),mode,*args]):sys.exit(1)
