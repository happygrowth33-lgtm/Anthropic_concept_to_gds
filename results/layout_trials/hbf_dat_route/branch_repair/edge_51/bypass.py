"""Offer different M6 crossings for direct SRAM-edge guide hits, keeping all terminal grid accesses."""
import sys,json
from pathlib import Path
from collections import Counter
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from plan_eco import read_rows,write_rows,reserve,resources,search,route,COUNT,NX,NY,audit
from review import sha
from search import search as price_search
if not __debug__:raise RuntimeError('Enable assertions')
P=570
def solve(grid,prior,branch,probe,report,dest,via=22):
    cap,used=reserve(grid,prior)
    for file,m in [('original.tsv',-100),('trial.tsv',100)]:
        for rows in read_rows(branch/file).values():
            for t in resources(rows)[0]:used[t+2*COUNT]+=m
    assert used.min()>=0
    state=read_rows(probe/'original.tsv')
    view=json.loads(report.read_text())
    def over():
        x=np.maximum(used-cap,0)
        return [int((x>0).sum()),int(x.sum())//100]
    original=over()
    print('Baseline',original,flush=True)
    assert original==[969,1043]
    limit=np.maximum(cap,used)
    avoid=limit.copy()
    mask=route.read_masks().reshape(NY,NX)
    selected={}
    for row in view['paired']:
        if row['layer']!='M6':continue
        x,y,r,t=row['box']
        for n,d in zip(row['nets'],row['trial_nm']):
            if d==0:selected[n]=row['box']
        for v in range(y//P-2,t//P+3):
            for u in range(x//P-2,r//P+3):
                avoid[4*COUNT+v*NX+u]=0
    assert set(selected)=={'net20906','net23877'}
    def adjust(rows,d):
        for i in resources(rows)[0]:used[i+2*COUNT]+=d
    for name in selected:adjust(state[name],-100)
    assert used.min()>=0
    edits={}
    stats=[]
    for name,box in selected.items():
        rows=state[name]
        a,b=sorted(route.terms(rows))
        print('Search',name,a,b,flush=True)
        fresh=price_search(a,b,cap,used,avoid,mask,via)
        assert set(route.terms(fresh))=={a,b}
        adjust(fresh,100)
        old,cuts=resources(rows)
        new,vs=resources(fresh)
        assert all(avoid[i+2*COUNT]>0 for i in new)
        x,y,r,t=box
        def gap(src):
            return min([max(0,x-x2,y-y2,x1-r,y1-t) for l,z,_,_,x1,y1,x2,y2 in src if l==6] or [None])
        assert gap(rows)==0 and (gap(fresh) is None or gap(fresh)>0)
        stats.append(dict(net=name,a=a,b=b,old_edges=len(old),edges=len(new),old_vias=cuts,vias=vs,
                          original_nm=gap(rows),trial_nm=gap(fresh)))
        print(stats[-1],flush=True)
        edits[name]=fresh
    assert not np.any(used>limit)
    write_rows(dest/'original.tsv',{n:state[n] for n in edits})
    write_rows(dest/'trial.tsv',edits)
    summary=dict(via_cost=via,before=original,after=over(),nets=stats,overflow_increases=int((used>limit).sum()),
                 parent=sha(probe/'original.tsv'),report=sha(report),grid_nm=P,added_exclusion_cells=2)
    print('Trial',summary['after'],flush=True)
    (dest/'routes.json').write_text(json.dumps(summary,indent=2)+'\n')
if __name__=="__main__":solve(*map(Path,sys.argv[1:7]),*map(int,sys.argv[7:]))
