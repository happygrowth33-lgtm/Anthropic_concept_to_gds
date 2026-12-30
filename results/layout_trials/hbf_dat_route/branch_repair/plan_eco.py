"""Reroute the merged point-to-point nets within the 73-guide trial's track budget."""
import csv
import heapq
import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'edge_relief'))
import route
import audit
from route import P,NX,NY,COUNT,read_rows,write_rows,tracks,wire


def reserve(grid,previous):
    cap,used=route.load_grid(grid)
    src,trial=(read_rows(previous/name) for name in ('original.tsv','trial.tsv'))
    assert len(src)==73 and set(src)==set(trial)
    for group,d in ((src,-100),(trial,100)):
        for rows in group.values():
            for u in tracks(rows):
                used[u+2*COUNT]+=d
    assert np.min(used)>=0
    return cap,used


def directions(p):
    x,y,z=p
    if z>2:yield x,y,z-1
    if z<7:yield x,y,z+1
    if z%2==0:
        if x>0:yield x-1,y,z
        if x+1<NX:yield x+1,y,z
    else:
        if y>0:yield x,y-1,z
        if y+1<NY:yield x,y+1,z


def search(a,b,cap,used,limit,blocked):
    """Join original M1 terminal accesses. Penalize vias and congested edges."""
    assert a!=b
    start=(*a,2)
    end=(*b,2)
    def estimate(p):
        return (abs(p[0]-b[0])+abs(p[1]-b[1]))*10+abs(p[2]-2)*22
    todo=[(estimate(start),0,start)]
    parent={}
    cost={start:0}
    while todo:
        _,c,p=heapq.heappop(todo)
        if cost[p]!=c:continue
        if p==end:break
        for q in directions(p):
            x,y,z=map(min,zip(p,q))
            if z<=4 and (blocked[p[1],p[0]] or blocked[q[1],q[0]]):continue
            if p[2]==q[2]:
                k=(z-2)*COUNT+y*NX+x
                if cap[k]<=0 or used[k]+100>limit[k]:continue
                inc=10+int(used[k])*5//int(cap[k])+(8 if used[k]+100>cap[k] else 0)
            else:
                inc=22
            if c+inc>=cost.get(q,10**9):continue
            parent[q]=p
            cost[q]=c+inc
            heapq.heappush(todo,(c+inc+estimate(q),c+inc,q))
    assert end in cost,(a,b)
    path=[end]
    while path[-1]!=start:path.append(parent[path[-1]])
    path.reverse()
    # Merge only collinear edges on the same metal layer.
    joints=[start]
    for u,v,w in zip(path,path[1:],path[2:]):
        if u[2]!=v[2] or v[2]!=w[2]:joints.append(v)
    joints.append(end)
    result=[wire((*a,1),start,1)]+[wire(u,v) for u,v in zip(joints,joints[1:])]+[wire(end,(*b,1),1)]
    edges,cuts,taps,length=audit.trace(result,True)
    assert taps=={(*a,1),(*b,1)} and len(edges)==len(tracks(result))
    return result


def resources(rows):
    if any(i>j for i,j,*_ in rows):
        assert len(rows)==2 and {v[:4] for v in rows}=={(1,2,1,0),(2,1,0,0)}
        assert rows[0][4:]==rows[1][4:]
        return set(),1
    return tracks(rows),sum(a!=b for a,b,*_ in rows)


def terminal(pin,rows):
    # Use the actual access already chosen by GRT. Some averaged pin locations
    # straddle a boundary. Refuse ambiguous matches and distances over 80 nm.
    u,v=pin[3:]
    dist=sorted((max(0,x*P-u,u-(x+1)*P,y*P-v,v-(y+1)*P),x,y) for x,y in route.terms(rows))
    assert dist and dist[0][0]<=80 and (len(dist)==1 or dist[0][0]<dist[1][0]),(pin,dist)
    return dist[0][1:]


def net_info(s):
    pins=defaultdict(dict)
    with (s/'terminals.tsv').open() as fp:
        for row in csv.DictReader(fp,delimiter='\t'):
            d=row['dir']
            group=pins[row['net']]
            assert d not in group
            group[d]=(row['inst'].replace('\\',''),row['pin'],row['cell'],int(row['x']),int(row['y']))
    return pins


def run(here,grid,prior,out):
    inp=here/'export'
    choices=json.loads((here/'choices.json').read_text())
    orig=read_rows(inp/'original.tsv')
    pins=net_info(inp)
    assert set(orig)==set(pins)
    assert set(orig).isdisjoint(read_rows(prior/'trial.tsv'))
    cap,used=reserve(grid,prior)
    limit=np.maximum(cap,used)
    def overflow():
        x=np.maximum(used-cap,0)
        return [int((x>0).sum()),float(x.sum()/100)]
    old=overflow()
    mask=route.read_masks().reshape(NY,NX)
    cut,plan,tips={},{},{}
    for j,e in choices.items():
        keys=[e['start']]+e['outputs']
        nodes=[e['launch']]+e['chain']+[e['sink']]
        for k,key in enumerate(keys):
            a,b=pins[key]['OUTPUT'],pins[key]['INPUT']
            assert (a[0],b[0])==tuple(nodes[k:k+2]) and b[1]=='A'
            assert a[1]==(e['pin'] if k==0 else 'Y')
            if k:assert a[2]=='BUFx2_ASAP7_75t_R'
            if k<len(keys)-1:assert b[2]=='BUFx2_ASAP7_75t_R'
        a=terminal(pins[keys[0]]['OUTPUT'],orig[keys[0]])
        b=terminal(pins[keys[-1]]['INPUT'],orig[keys[-1]])
        if a==b:
            assert orig[keys[0]]==orig[keys[-1]] and not resources(orig[keys[0]])[0]
        for key in keys:
            cut[key]=orig[key]
            for t in resources(orig[key])[0]:used[t+2*COUNT]-=100
        tips[j]=a,b
    assert np.min(used)>=0
    cells=[]
    summary=[]
    for j,e in choices.items():
        a,b=tips[j]
        rows=search(a,b,cap,used,limit,mask) if a!=b else orig[e["start"]]
        for v in resources(rows)[0]:used[v+2*COUNT]+=100
        plan[e['start']]=rows
        oldnets=[e['start']]+e['outputs']
        cells.append([j,e['start'],e['launch'],e['pin'],e['sink'],','.join(e['chain']),','.join(e['outputs'])])
        pre=[sum(len(resources(cut[k])[0]) for k in oldnets),sum(resources(cut[k])[1] for k in oldnets)]
        es,vs=resources(rows)
        post=len(es),vs
        summary.append(dict(bit=j,removed=len(e['chain']),old_edges=pre[0],new_edges=post[0],
                            old_vias=pre[1],new_vias=post[1],start=a,end=b))
    assert np.all(used<=limit)
    report=dict(before=old,after=overflow(),increased_overflow=int((used>limit).sum()),chains=summary,
                removed=len(cut)-len(plan),total_nets=len(plan))
    for name in ('old_edges','new_edges','old_vias','new_vias'):
        report[name]=sum(item[name] for item in summary)
    assert report['new_edges']<report['old_edges'] and report['new_vias']<report['old_vias']
    out.mkdir(exist_ok=True)
    write_rows(out/'original.tsv',cut)
    write_rows(out/'trial.tsv',plan)
    (out/'chains.tsv').write_text(''.join('\t'.join(row)+'\n' for row in cells))
    (out/'plan.json').write_text(json.dumps(report,indent=2)+'\n')
    del report['chains']
    print('PLAN_OK',report)


if __name__=='__main__':
    if not __debug__:raise RuntimeError('enable assertions')
    run(*map(Path,sys.argv[1:]))
