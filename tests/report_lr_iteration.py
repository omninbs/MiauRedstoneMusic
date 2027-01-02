"""Compare two verified builds, including the air-to-solid ratio and each axis."""
import argparse
import csv
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parent))
from report_lr_materials import compare

COUNTS = ('体积','非空气','音符盒','中继器','空气','非音符盒材料')


def counts(row):
    x,y,z = row['size']
    v,b = row['volume'],row['blocks']
    mats = row['materials']
    if min(x,y,z)<=0 or x*y*z!=v or not 0<=b<=v or v-b!=row['air']:
        raise ValueError('inconsistent bounding box')
    return dict(zip(COUNTS,(v,b,mats.get('note_block',0),mats.get('repeater',0),
                            v-b,b-mats.get('note_block',0))),X=x,Y=y,Z=z)


def metrics(items):
    total = {k:sum(d[k] for d in items.values()) for k in COUNTS}
    for name,d in [*items.items(),('合计',total)]:
        yield name,dict(d,空气除以非空气=d['空气']/d['非空气'] if d['非空气'] else None)


def delta(old,new):
    if old is None or new is None:
        return None,None
    return new-old,100*(new-old)/old if old else None


def table(previous,current):
    compare(previous,current)
    def collect(rows):
        return dict(metrics({s:counts(rows[s]) for s in sorted(rows)}))
    a,b = collect(previous),collect(current)
    for song,values in a.items():
        for k,x in values.items():
            y = b[song][k]
            yield song,k,x,y,*delta(x,y)


def checked(folder,summary):
    rows = json.loads(summary.read_bytes())
    sources = {}
    for song,row in rows.items():
        metadata = json.loads((folder/(song+'.json')).read_bytes())
        sources[song] = metadata['source_sha256']
        if hashlib.sha256((folder/(song+'.schem')).read_bytes()).hexdigest()!=row['sha256']:
            raise ValueError(f'{song} structure differs from audited file')
    return rows,sources


def write(old_folder,old_summary,folder,summary):
    previous,sources = checked(old_folder,old_summary)
    current,other = checked(folder,summary)
    if sources!=other:
        raise ValueError('different input NBS hashes')
    write_tables(previous,current,summary.parent,old_folder.name,folder.name)


def write_tables(previous,current,out,old_label,new_label):
    """Write comparable rows after the caller has verified both inputs."""
    rows = list(table(previous,current))
    header = ['样本','指标','上次','本次','增减','相对变化 (%)']
    with (out/'iteration.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer = csv.writer(f)
        writer.writerow(header)
        writer.writerows(rows)
    lines = ['# 结构迭代验收','',
             f'从 `{old_label}` 到 `{new_label}`。两版 NBS 哈希相同，结构哈希与各自通过的 Paper 报告一致。',
             '包围盒按 X × Y × Z 计，体积与空气按各自包围盒逐曲求和。密度为总空气除以总非空气。基数为零或无法计算时以 — 表示。',
             '','| '+' | '.join(header)+' |','|---|---|---:|---:|---:|---:|']
    for name,key,x,y,d,p in rows:
        def fmt(v):
            return '—' if v is None else f'{v:.6f}' if isinstance(v,float) else str(v)
        pct = '—' if p is None else f'{p:+.4f}'
        lines.append(f'| {name} | {key} | {fmt(x)} | {fmt(y)} | {fmt(d)} | {pct} |')
        if name=='合计':
            print(lines[-1])
    (out/'iteration.md').write_text('\n'.join(lines)+'\n',encoding='utf8')


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('old_folder','old_summary','folder','summary'):
        parser.add_argument(name,type=Path)
    write(**vars(parser.parse_args()))
