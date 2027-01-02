"""Compare independent Paper runs for one or more Gray regression fixtures."""
from hashlib import sha256
import json
from pathlib import Path
import sys

from report_lr_iteration import write_tables


def collect(folders):
    rows = {}
    inputs = {}
    for folder in folders:
        path, = folder.glob('*_denseLR.schem')
        name = path.stem
        info = json.loads(path.with_suffix('.json').read_bytes())
        report = json.loads((folder/'summary.json').read_bytes())
        row = report.get(name,report)
        if name in inputs or not row['passed'] or row['radius_at_ear']>=46:
            raise ValueError(f'invalid or duplicate fixture {folder}')
        if row['sha256']!=sha256(path.read_bytes()).hexdigest():
            raise ValueError(f'changed structure {folder}')
        source = folder/(name.removesuffix('_denseLR')+'.nbs')
        inputs[name] = sha256(source.read_bytes()).hexdigest()
        if inputs[name]!=info['source_sha256']:
            raise ValueError(f'changed NBS {folder}')
        rows[name] = row
    return rows,inputs


def compare(out,old_label,new_label,pairs):
    before,after = zip(*pairs)
    old,sources = collect(before)
    new,other = collect(after)
    if sources!=other:
        raise ValueError('different inputs')
    out.mkdir(exist_ok=True,parents=True)
    write_tables(old,new,out,old_label,new_label)


if __name__=='__main__':
    out,old,new,*folders = sys.argv[1:]
    if not folders or len(folders)%2:
        raise SystemExit('expected old/new fixture directory pairs')
    compare(Path(out),old,new,[(Path(a),Path(b)) for a,b in zip(folders[::2],folders[1::2])])
