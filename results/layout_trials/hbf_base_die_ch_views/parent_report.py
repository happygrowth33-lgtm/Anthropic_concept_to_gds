"""Track the evolving parent critical path. Capture early stages without changing constraints."""
import re,json,sys
from pathlib import Path

def parse(p):
    report=p.read_text()
    wns=float(re.search(r'^worst slack max\s+(-?[\d.]+)',report,re.M)[1])
    paths=[]
    for group in report.split("Startpoint: ")[1:]:
        m=re.search(r'(-?[\d.]+)\s+slack \(',group)
        if not m or "Endpoint: " not in group: continue
        row=dict(start=group.split()[0],end=group.split('Endpoint: ')[1].split()[0],
                 path_type=group.split('Path Type: ')[1].split()[0],slack_ps=float(m[1]))
        if row not in paths:paths.append(row)
    target=min((p for p in paths if p['path_type']=='max'),key=lambda r:r['slack_ps'])
    assert abs(wns-target['slack_ps'])<0.02
    return dict(wns_ps=wns,worst=target,negative_paths_shown=[q for q in paths if q['slack_ps']<0])

def main(src,out):
    sn={}
    for name in ('2_floorplan_final','3_global_place','3_resizer','3_detailed_place','4_cts_final','4_cts_balanced'):
        p=src/(name+'.rpt')
        if p.is_file() and p.stat().st_size:sn[name]=parse(p)
    assert set(sn)>={'2_floorplan_final','3_global_place'}
    state=dict(scope='Estimated parent timing. Two provisional child models. The global placement report precedes resizing and detailed placement.',stages=sn)
    out.write_text(json.dumps(state,indent=2)+'\n')
    print([(k,v['wns_ps']) for k,v in sn.items()])

if __name__=='__main__':
    main(Path(sys.argv[1]),Path(sys.argv[2]))
