"""Summarize distinct SS endpoints and FF/SS slack through selected pin groups.
These are OpenSTA paths queried through cell outputs and a capped SS sample.
"""
import json,sys,hashlib,gzip,csv
from pathlib import Path
from collections import Counter,defaultdict
def main(src,target):
    target.mkdir(exist_ok=True)
    branches=defaultdict(dict)
    evidence={}
    for corner in ('SS','FF'):
        source=src/corner/'probe.log'
        lines=source.read_text().splitlines()
        assert 'CONTROL_INPUT_OK '+corner in lines and 'CONTROL_COMPLETE '+corner in lines
        assert lines[-1].startswith('finished 0 peak')
        assert not any(s.startswith(('[ERROR','[WARNING EST-0026]')) for s in lines)
        paths=defaultdict(dict)
        for line in lines:
            if line.startswith('CONTROL_PATH '):
                _,c,cell,mode,t,start,end=line.split()
                assert c==corner
                paths[cell,mode][end]=float(t),start
            elif line.startswith('CONTROL_GROUP '):
                _,c,cell,mode,n,u,bad,limit=line.split()
                rows=paths[cell,mode]
                assert len(rows)==int(u)==int(n)
                assert sum(v<0 for v,s in rows.values())==int(bad)
                worst=min((v,start,end) for end,(v,start) in rows.items())
                if cell!='block':
                    assert len(rows)<int(limit)
                    branches[cell][corner+'_'+mode]=dict(endpoints=len(rows),failed=int(bad),worst_ps=worst[0])
                else:
                    assert (c,mode,len(rows),int(bad))==('SS','max',4608,1264)
                    starts=Counter(s for v,s in rows.values() if v<0)
                    sample=dict(query_limit_per_group=int(limit),distinct=len(rows),failing=int(bad),worst_slack_ps=worst[0],
                                worst_start=worst[1],worst_end=worst[2],top_10_startpoints=dict(starts.most_common(10)))
                    assert max(starts.values())==938 and worst[0]==-171.9238
        data=source.read_bytes()
        evidence[corner]=hashlib.sha256(data).hexdigest()
        (target/(corner+'.log.gz')).write_bytes(gzip.compress(data,mtime=0))
    assert len(branches)==5 and all(len(d)==4 for d in branches.values())
    assert min(row['FF_min']['worst_ps'] for row in branches.values())==135.406
    model=dict(scope='Guided 93-buffer trial. Group-limited SS sample at 1000 ps and 200 ps I/O, no signoff.',
               branches=branches,ss_sample=sample,log_sha256=evidence)
    (target/'summary.json').write_text(json.dumps(model,indent=2)+'\n')
    print('HBF_CONTROL',len(branches),sample['distinct'],sample['failing'],next(iter(sample['top_10_startpoints'])))
if __name__=='__main__':main(*map(Path,sys.argv[1:]))
