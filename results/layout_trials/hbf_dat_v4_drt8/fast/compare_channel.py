"""Compare DRT observations only for completed reroutes in identical regional windows."""
from pathlib import Path
from collections import Counter
import json,sys


def summarize(root,tags):
    output=[]
    old={}
    parent=None
    for tag in tags:
        geom=json.loads((root/(tag+'-geometry.json')).read_text())
        drc=json.loads((root/(tag+'-drc.json')).read_text())
        assert not geom['approved'] and not drc['approved'] and drc['odb']==geom['trial_odb']
        nets=geom['nets']
        assert len(nets)==12
        boxes=[w['box_nm'] for w in drc['windows']]
        manifest=(geom['parent_def'],geom['netlist'],geom['other_bytes'],boxes,sorted(nets))
        if parent is None:parent=manifest
        assert manifest==parent
        marks=Counter(map(tuple,drc['findings']))
        routed={n:v['route_sha256'] for n,v in nets.items()}
        assert drc['unique_findings']==marks.total()
        impacted=sorted(k for k,v in drc['by_signal'].items() if v)
        assert sum(drc['by_signal'].values())==marks.total()
        assert all(len({n for n in nets if 'net:'+n in m[1].split()})==1 for m in marks)
        total=geom['totals']['modified']
        r=dict(id=tag,signals=sorted(nets),affected=impacted,windows=[w['raw_count'] for w in drc['windows']],
               findings=marks.total(),types=Counter(row[0][16:] for row in marks.elements()),**total)
        if old:
            moved=sorted(k for k in nets if old[k]!=routed[k])
            assert set(moved)<=set(output[-1]['affected'])
            assert geom['trial_def']!=prior
            r.update(rerouted=moved,removed=(last-marks).total(),added=(marks-last).total(),retained=(last&marks).total())
        old=routed
        last=marks
        prior=geom['trial_def']
        output.append(r)
    return dict(approved=False,local_only=True,scope='All inputs are independent variants of Short2. Marker identity includes rule, sources and coordinates. The new centerlines are covered, not the entire chip.',rounds=output)


if __name__=='__main__':
    root,dest,*tags=sys.argv[1:]
    result=summarize(Path(root),tags)
    Path(dest).write_text(json.dumps(result,indent=2)+'\n')
    for entry in result['rounds']:
        print(entry['id'],entry['windows'],entry['findings'],entry.get('removed'),entry.get('added'))
