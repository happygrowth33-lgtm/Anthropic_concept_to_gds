"""Reduce paired placement-timing logs to a table, retaining timing through the 27 selected gates separately."""
from pathlib import Path
import csv
import re
import json
import shutil
import hashlib
import sys

def one(expression,source):
    items=re.findall(expression,source,re.M)
    assert len(items)==1, (expression,items[:4])
    return items[0]


def read_trial(path):
    text=path.read_text()
    assert 'GATHER_STA_COMPLETE' in text and 'GATHER_TARGETS 27' in text
    assert '[ERROR' not in text and 'stopping only this trial' not in text
    parts=re.split(r'^GATHER_GROUP (?:whole|outputs) (?:max|min)\n',text,flags=re.M)
    assert len(parts)==5
    pre,mx,ymx,mn,ymn=parts
    def field(k):return float(one(r"^"+k+r" ([-\d.]+)$",text))
    def slacks(t):return list(map(float,re.findall(r'^\s*([-\d.]+)\s+slack \(',t,re.M)))
    def group(t):return [l.split(' (')[0] for l in re.findall(r'^Endpoint: (.*)$',t,re.M)]
    sg=re.search(r'^\s*([-\d.]+)\s+[-\d.]+\s+[\^v]\s+u_stage/sg_x\[\d+\] ',mx,re.M)
    count=len(re.findall('^GATHER_CHANGED',text,re.M))
    if count:
        assert count==int(one(r'^GATHER_DRIVE_LEGAL \w+ (\d+)$',pre))
    row=dict(trial=path.stem[4:],drivers_changed=count,setup_ps=field('worst slack max'),hold_ps=field('worst slack min'),
             setup_tns_ps=field('tns max'),hold_tns_ps=field('tns min'),
             through_27_setup_ps=min(slacks(ymx)),through_27_hold_ps=min(slacks(ymn)),
             worst_setup_to=group(mx)[0],through_27_setup_to=group(ymx)[0],
             stage_to_sg_arc_ps=float(sg[1]) if sg else None)
    assert row['setup_ps']==min(slacks(mx)) and row['hold_ps']==min(slacks(mn))
    return row,dict(sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                    models=re.findall(r'^GATHER_MODEL (\S+)$',pre,re.M),
                    setup_groups=list(zip(group(mx),slacks(mx))),hold_groups=list(zip(group(mn),slacks(mn))))


def main(directory):
    out=Path(__file__).resolve().parent/'gather'
    runs=[]
    sources={}
    for k in ['original','moved','critical','six','weight_new','tt_base','tt_new','boost','boost6','boost_full']:
        path=directory/('sta_'+k+'.txt')
        if not path.is_file() or 'GATHER_STA_COMPLETE' not in path.read_text():continue
        result,sources[k]=read_trial(path)
        runs.append(result)
        shutil.copyfile(path,out/path.name)
        print(k,result['setup_ps'],result['setup_tns_ps'],result['through_27_setup_ps'],result['through_27_hold_ps'])
    assert {'original','moved'}<=sources.keys()
    with (out/'timing.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(runs[0]))
        w.writeheader();w.writerows(runs)
    summary=dict(scope='TT placement estimate at 1000 ps. Same SDC, including 670 ps external delay for sg. Not routed or extracted.',
                 trials=runs,detail=sources)
    (out/'timing.json').write_text(json.dumps(summary,indent=2)+'\n')


if __name__=='__main__':
    main(Path(sys.argv[1]))
