"""Run the project's full single-worker check. Also retain each core box, its counts and metal areas."""
from pathlib import Path
import csv
import json
import sys
import drc_asap7 as checks
from arrays import sha


def run(folder):
    src=folder/'npu_channel_parent.gds'
    signature=json.loads((folder/'stream.json').read_text())['sha256']
    assert sha(src)==signature
    workers=1
    raw=checks.one
    n=0
    count=0
    with (folder/'windows.csv').open('x',newline='') as f:
        out=csv.writer(f,lineterminator='\n')
        out.writerow(['window','x1','y1','x2','y2','markers','rules','upper_only']+[f'M{i}_dbu2' for i in range(1,10)])
        def logged(job):
            nonlocal n,count
            data=raw(job)
            if job!='latchup':
                hits,rules,areas,short=data
                n+=1
                count+=len(hits)
                out.writerow([n,*job,len(hits),len(rules),int(short),*areas])
                if n%10==0:f.flush()
            return data
        checks.one=logged
        try:
            checks.main(str(src),str(folder/'parent_drc.json'),workers)
        finally:
            checks.one=raw
    report=json.loads((folder/'parent_drc.json').read_text())
    assert n==report['windows']==22*265
    assert report['rules_checked']==266 and report['violations']==count
    assert report['top']=='npu_channel_parent_trial' and report['upper_metals_only']==0
    assert sha(src)==signature
    print('CHANNEL_PARENT_DECK',n,report['rules_checked'],count)


if __name__=='__main__':
    if not __debug__:raise RuntimeError('enable assertions')
    run(Path(sys.argv[1]))
