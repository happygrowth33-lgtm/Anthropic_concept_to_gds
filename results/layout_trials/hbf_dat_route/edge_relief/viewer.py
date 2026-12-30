"""Render a portable comparison of the reopened HBF_DAT routing guides."""
from pathlib import Path
import csv
import json
import sys
from route import read_rows, P, XMAX, YMAX

D=Path(__file__).resolve().parent
R=D/'measured'


def segments(records):
    # Preserve nonuniform cells at the top and right edges.
    def head(x,upper):
        return (x+(upper if x+2*P>upper else x+P))/2000
    def tail(x):
        return (x+(x//P-1)*P)/2000
    return [[a,b,head(x,XMAX),head(y,YMAX),tail(u),tail(v)]
            for a,b,t,c,x,y,u,v in records]


def build(folder,output):
    before,after=(read_rows(folder/f) for f in ['original.tsv','trial.tsv'])
    assert len(before)==len(after)==69 and set(before)==set(after)
    totals=json.loads((R/'resources.json').read_text())
    timing=json.loads((R/'timing.json').read_text())
    labels=list(csv.DictReader((R/'routes.csv').open()))
    nets=[]
    for item in labels:
        key=item['net']
        nets.append(dict(key=key,group=item['group'],lines=[segments(before[key]),segments(after[key])],
                         nm=[float(item['guide_length_nm_'+s]) for s in ['before','after']],
                         vias=[int(item['via_steps_'+s]) for s in ['before','after']]))
    assert round(sum(x['nm'][0] for x in nets))==totals['before']['length_nm']
    assert round(sum(x['nm'][1] for x in nets))==totals['after']['length_nm']
    nets.sort(key=lambda x:x['nm'][1]-x['nm'][0])
    macros=[]
    for line in (D.parent/'measured/verify.log').read_text().splitlines():
        if line.startswith('MACRO '):
            _,model,name,a,b,c,d,orient=line.split()
            macros.append([name.replace(chr(92),''),*[int(x)/1000 for x in (a,b,c,d)]])
    reports=json.loads((R/'progress.json').read_text())
    snapshots={str(r['pass_number']):[] for r in reports['locations']}
    for row in csv.DictReader((R/'locations.csv').open()):
        if row['rule']!='Short':continue
        box=[int(row[n])/1000 for n in ('x1_nm','y1_nm','x2_nm','y2_nm')]
        keys=[s[4:] for s in row['sources'].split() if s.startswith('net:')]
        snapshots[row['pass']].append([*box,keys,row['layer']])
    assert len(macros)==11 and len(snapshots['26'])==14
    for record in reports['locations']:
        assert len(snapshots[str(record['pass_number'])])==record['shorts']
    data=dict(nets=nets,macros=macros,snapshots=snapshots,timing=timing,
              history=reports['locations'],last=reports['registered_passes'][-1])
    src=(D/'compare.html').read_text()
    assert src.count('/*DATA*/')==1
    output.write_text(src.replace('/*DATA*/',json.dumps(data,ensure_ascii=False,separators=(',',':')).replace('<',r'\u003c')))
    print('VIEWER',output.name,output.stat().st_size,len(nets),list(timing))


if __name__=='__main__':
    build(Path(sys.argv[1]),Path(sys.argv[2]))
