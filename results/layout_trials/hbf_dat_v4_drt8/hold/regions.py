"""Evaluate the same GDS rule windows at the buffer site and the eight earlier repairs."""
from collections import Counter
from pathlib import Path
import hashlib
import json
import sys


def evaluate(gds, dest, large):
    import drc_asap7 as drc
    drc.start(str(gds))
    assert abs(drc.DBU-0.00025)<1e-12
    boxes=[[35,84,41,90]]
    if large:
        # Half-open windows. The checker itself uses a 2 um context around each.
        y=[163,183,203,223,243,263,279]
        boxes.extend([[103,a,115,b] for a,b in zip(y,y[1:])])
    windows=[]
    for box in boxes:
        results,names,areas,upper=drc.window(tuple(round(v/drc.DBU) for v in box))
        assert not upper and len(names)>=265
        counts=Counter((scope,rule) for rule,scope,_,_ in results)
        windows.append(dict(core_um=box, rules=len(names), reported=len(results),
            marks=sorted(results), grouped=[(o,r,n) for (o,r),n in sorted(counts.items())]))
        print('LOCAL_RULES',box,len(names),sorted(counts.items())[:7])
    with gds.open('rb') as f:
        h=hashlib.sha256()
        for block in iter(lambda:f.read(1048576),b''):
            h.update(block)
    dest.write_text(json.dumps(dict(gds=h.hexdigest(),dbu_um=drc.DBU,windows=windows),separators=(',',':'))+'\n')


def compare(measured,a,b):
    inputs=json.loads((measured/'physical.json').read_text())
    reports=[json.loads(path.read_text()) for path in [a,b]]
    assert [r['gds'] for r in reports]==[inputs['gds']['original'],inputs['gds']['trial']]
    base,trial=[r['windows'][0] for r in reports]
    assert base['core_um']==trial['core_um']==[35,84,41,90]
    assert len(reports[0]['windows'])==1 and len(reports[1]['windows'])==7
    old,new=[Counter(json.dumps(x) for x in r['marks']) for r in [base,trial]]
    repair=reports[1]['windows'][1:]
    full=Counter((scope,rule) for r in repair for rule,scope,_,_ in r['marks'])
    result=dict(base_gds=reports[0]['gds'],trial_gds=reports[1]['gds'],region_um=base['core_um'],
        rules=base['rules'],baseline=base['grouped'],trial=trial['grouped'],
        added=[json.loads(x) for x in (new-old).elements()],removed=[json.loads(x) for x in (old-new).elements()],
        repair_windows_um=[r['core_um'] for r in repair],repair_marks=[(s,r,n) for (s,r),n in sorted(full.items())],
        repair_counts={source:sum(n for (s,r),n in full.items() if s==source) for source in ['cells','power','wires']},
        scope='ASAP7 and project GDS rule windows. Latch-up and whole-block DRC excluded. Coordinates in marker records are GDS DBU.',approved=False)
    print('SITE',base['reported'],trial['reported'],len(result['added']),len(result['removed']))
    print('REPAIRS',result['repair_counts'],result['repair_marks'][:10])
    (measured/'regions.json').write_text(json.dumps(result,indent=2)+'\n')


if __name__=='__main__':
    if sys.argv[1]=='compare':
        compare(*map(Path,sys.argv[2:]))
    else:
        evaluate(Path(sys.argv[1]),Path(sys.argv[2]),sys.argv[3]=='trial')
