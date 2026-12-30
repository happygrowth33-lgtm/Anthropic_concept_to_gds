"""Keep every existing site. Search the full feasible placement region for unmatched sinks."""
from pathlib import Path
import csv,json,sys
import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import min_weight_full_bipartite_matching
from slots import load_floorplan

def solve(base,tt,old,dest):
    terms,available,signals=load_floorplan(base,tt)
    with old.open() as f: original=list(csv.reader(f,delimiter='\t'))
    occupied={r[3] for r in original}
    assigned={r[2] for r in original}
    bynet={q[1]:q for q in signals}
    byslot={r[3]:r for r in available}
    assert len(available)==len(byslot) and len(signals)==len(bynet)==3067
    assert len(occupied)==len(assigned)==len(original)==2763
    for drv,pin,name,fill,fm,a,b,o,*_ in original:
        assert bynet[name][2:4]==(pin,drv) and byslot[fill]==(int(a),int(b),o,fill,fm)
    free=[q for q in available if q[3] not in occupied]
    coords=np.array([(q[0]+270,q[1]+135) for q in free],dtype=np.int64)
    extra=sorted([q for q in signals if q[1] not in assigned],reverse=True)
    n=len(extra)
    assert n==304
    # The original 63% leg limit and 12 µm sum-of-lengths allowance remain unchanged.
    # No radial pre-filter around the geometric midpoint. Prefer shorter worst legs.
    cost=[];row=[];col=[];counts=[];maxcost=0
    for i,(slew,net,pin,drv,x,y,u,v) in enumerate(extra):
        direct=abs(x-u)+abs(y-v)
        d1=np.abs(coords[:,0]-x)+np.abs(coords[:,1]-y)
        d2=np.abs(coords[:,0]-u)+np.abs(coords[:,1]-v)
        longer=np.maximum(d1,d2)
        legal=np.flatnonzero((100*longer<=63*direct)&(d1+d2<=direct+12000))
        counts.append(len(legal))
        if not len(legal):continue
        value=longer[legal]+d1[legal]+d2[legal]-direct
        # At most n-1 of these sites can be taken by other unmatched sinks.
        best=np.argsort(value,kind='stable')[:n]
        maxcost=max(maxcost,int(value[best].max()))
        row.extend([i]*len(best)); col.extend(legal[best].tolist()); cost.extend(value[best].tolist())
    # One private fallback column per net. Minimise misses before distance.
    missing=(maxcost+1)*(n+1)
    row.extend(range(n));col.extend(len(free)+i for i in range(n));cost.extend([missing]*n)
    graph=csr_matrix((np.array(cost,dtype=np.int64),(row,col)),shape=(n,len(free)+n))
    rr,cc=min_weight_full_bipartite_matching(graph)
    result=[];skipped=[];offsets=[]
    for i,idx in sorted(zip(rr,cc)):
        slew,net,pin,drv,x,y,u,v=extra[i]
        if idx>=len(free):
            skipped.append(dict(net=net,pin=pin,eligible=counts[i]));continue
        a,b,o,name,master=free[idx];px=a+270;py=b+135
        direct=abs(x-u)+abs(y-v);d1=abs(px-x)+abs(py-y);d2=abs(px-u)+abs(py-v)
        assert max(d1,d2)*100<=direct*63 and d1+d2<=direct+12000
        offsets.append((abs(2*px-x-u)+abs(2*py-y-v))/2000)
        result.append((drv,pin,net,name,master,a,b,o,slew,direct,d1,d2))
    plan=original+result
    assert len(plan)==len({r[3] for r in plan})==len({r[2] for r in plan})
    with (dest/'expanded.tsv').open('w',newline='') as f:
        csv.writer(f,delimiter='\t',lineterminator='\n').writerows(plan)
    assert (dest/'expanded.tsv').read_bytes().startswith(old.read_bytes())
    summary=dict(tt_slew= len(terms),eligible=len(signals),fixed=len(original),previously_unmatched=n,
                 recovered=len(result),assigned=len(plan),unmatched=len(skipped),unmatched_without_any_free_legal_site=counts.count(0),
                 total_unaddressed=len(terms)-len(plan),footprint_um2=round(len(plan)*.54*.27,4),
                 max_leg_fraction=.63,max_extra_nm=12000,new_sites_over_14um_from_midpoint=sum(x>14 for x in offsets),
                 max_offset_um=max(offsets,default=None),unmatched_nets=skipped)
    (dest/'expanded.json').write_text(json.dumps(summary,indent=2)+'\n')
    print({k:v for k,v in summary.items() if k!='unmatched_nets'},flush=True)
if __name__=='__main__':solve(*map(Path,sys.argv[1:]))
