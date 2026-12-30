"""Cost sweep for the two SRAM-edge nets using the parent router and adjustable via cost."""
from plan_eco import directions,heapq,NX,COUNT,wire,audit,tracks
def search(a,b,cap,used,limit,blocked,via):
    """Join original M1 terminal accesses. Penalize vias and congested edges."""
    assert a!=b
    start=(*a,2)
    end=(*b,2)
    def estimate(p):
        return (abs(p[0]-b[0])+abs(p[1]-b[1]))*10+abs(p[2]-2)*via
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
                inc=via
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
