"""Combine three overlapping DRC windows and validate coverage of every new centerline."""
from collections import Counter
from pathlib import Path
import sys, json
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from verify import marks,sha

boxes=[[92500,87000,115000,153000],[92500,151000,115000,217000],[92500,215000,115000,281000]]


def measure(geom,dirs,dest):
    rec=json.loads(geom.read_text())
    x0,y0,x1,y1=rec['bbox_nm']
    assert all(a+1500<=x0<x1<=b-1500 for a,_,b,_ in boxes)
    assert boxes[0][1]+1500<=y0<y1<=boxes[-1][-1]-1500
    assert len(dirs)==len(boxes)==3
    assert all(a[-1]>=b[1]+2000 for a,b in zip(boxes,boxes[1:]))
    union=Counter()
    slabs=[]
    for d,box in zip(dirs,boxes):
        log=(d/'run.log').read_text()
        key=' '.join(map(str,box))
        assert log.splitlines().count('BOX_DBU '+key)==1 and log.count('DRC_END')==1
        assert log.splitlines()[-1].startswith('finished 0 ')
        checks=[row[:64] for row in (d/'inputs.sha').read_text().splitlines()]
        assert checks==[rec['trial_odb'],sha(d/'check.tcl')]
        seen=marks(d/'markers.rpt')
        slabs.append(dict(box_nm=box,raw_count=seen.total(),log=sha(d/'run.log'),rpt=sha(d/'markers.rpt'),script=checks[1]))
        union |= seen
    sources={name:sum(n for k,n in union.items() if ('net:'+name) in k[1].split()) for name in rec['nets']}
    report=dict(approved=False,odb=rec['trial_odb'],windows=slabs,unique_findings=union.total(),findings=list(union.elements()),by_signal=sources,
                scope='Local OpenROAD pre-fill DRC over the new route bounding box with at least 1.5 um margin. Overlap counted once. Does not cover the old routes or the whole block.')
    dest.write_text(json.dumps(report,indent=2)+'\n')
    print('CORRIDOR',report['unique_findings'],sources)

if __name__=='__main__':
    if len(sys.argv)==1:
        for box in boxes:print(*box)
    else:
        geom,dest,*dirs=map(Path,sys.argv[1:])
        measure(geom,dirs,dest)
