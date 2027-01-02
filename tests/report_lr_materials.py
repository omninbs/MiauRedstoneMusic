"""Compare actual non-air inventories from two completed Paper audit reports."""
import argparse
import csv
import json
from pathlib import Path


def compare(previous, current):
    if not previous or previous.keys() != current.keys():
        raise ValueError('need the same set of audited structures')
    rows = []
    totals = []
    for name in sorted(previous):
        before, after = previous[name], current[name]
        if not before['passed'] or not after['passed']:
            raise ValueError(f'{name} has an incomplete Paper audit')
        if any(before[k]!=after[k] for k in ('source_events','ticks','tempo','folded_events')):
            raise ValueError(f'{name} changed score metadata')
        a, b = before['materials'], after['materials']
        if sum(a.values()) != before['blocks'] or sum(b.values()) != after['blocks']:
            raise ValueError(f'{name} inconsistent inventory')
        for item in sorted(a.keys()|b.keys()):
            old, new = a.get(item,0), b.get(item,0)
            rows.append((name,item,old,new,old-new))
        totals.append((name,a['note_block'],b['note_block'],a['repeater'],b['repeater'],
                       before['blocks'],after['blocks'],after['radius_at_ear']))
    return rows,totals


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline',type=Path,help='previous summary.json')
    parser.add_argument('report',type=Path,help='new summary.json')
    args = parser.parse_args()
    rows, totals = compare(*(json.loads(p.read_text(encoding='utf8')) for p in (args.baseline,args.report)))
    with args.report.with_name('materials.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer = csv.writer(f)
        writer.writerow(('结构','方块 ID','上一版','本版','节省数量（负数为增加）'))
        writer.writerows(rows)
    for row in totals:
        print(*row)
    print('Total', *(sum(column) for column in list(zip(*totals))[1:-1]))
    if any(n>old or r>rep or b>blocks or radius>=46
           for _,old,n,rep,r,blocks,b,radius in totals):
        raise SystemExit('material or radius regression')
