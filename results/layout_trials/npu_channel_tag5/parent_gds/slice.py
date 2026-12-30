"""Run the unmodified rules and window function on a checked range of row-major cores."""
import csv
import hashlib
import json
from pathlib import Path
import sys
import time
import drc_asap7 as checks
import mdrc
from arrays import sha


def run(folder,start,stop,name):
    gds=folder/'npu_channel_parent.gds'
    digest=json.loads((folder/'stream.json').read_text())['sha256']
    assert digest==sha(gds)
    checks.start(str(gds))
    assert not checks.OURS and checks.WINDOW==30 and checks.MARGIN==2 and checks.DBU==.00025
    box=mdrc.extent()
    assert tuple(box)==(0,0,2598912,31781568)
    def steps(limit):
        n=round(limit*checks.DBU/checks.WINDOW)
        return [limit*i//n for i in range(n)]+[limit+1]
    xs,ys=steps(box[2]),steps(box[3])
    cores=[(a,b,c,d) for b,d in zip(ys,ys[1:]) for a,c in zip(xs,xs[1:])]
    assert len(cores)==5830 and 1<=start<=stop<=len(cores)
    far,broken=checks.one('latchup')
    assert broken==0 and all(v['devices']==0 for v in far.values())
    before=time.monotonic()
    total=0
    with (folder/(name+'.csv')).open('x',newline='') as f,(folder/(name+'.jsonl')).open('x') as log:
        w=csv.writer(f,lineterminator='\n')
        w.writerow(['window','x1','y1','x2','y2','markers','rules','upper_only']+[f'M{i}_dbu2' for i in range(1,10)])
        for k in range(start,stop+1):
            args=cores[k-1]
            found,names,areas,upper=checks.one(args)
            assert len(names)==266 and not upper
            for row in found:log.write(json.dumps([k,*row])+'\n')
            total+=len(found)
            if found:log.flush()
            w.writerow([k,*args,len(found),len(names),int(upper),*areas])
            if k%10==0:f.flush()
            if k%100==0 or k in (start,stop):
                print('CHANNEL_CORE',k,total,'markers',round(time.monotonic()-before),'s',flush=True)
    assert sha(gds)==digest
    summary=dict(first=start,last=stop,core_count=stop-start+1,rules=len(names),markers=total,
                 rule_ids=sorted(names),latchup=far,window_sha256=sha(folder/(name+'.csv')),
                 marker_sha256=sha(folder/(name+'.jsonl')),gds_sha256=digest)
    (folder/(name+'.json')).write_text(json.dumps(summary,indent=2)+'\n')


if __name__=='__main__':
    if not __debug__:raise ValueError('requires assertions')
    run(Path(sys.argv[1]),int(sys.argv[2]),int(sys.argv[3]),sys.argv[4])
