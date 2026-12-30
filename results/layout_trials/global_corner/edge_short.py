"""Rebuild only the guides of the 31 nets driving failing TT slew pins on edge B.

Use the original global cells at every terminal and route on M6/M7 over the
SRAM M1–M4 obstructions. Check the 3-D tree of global cells independently.
No detailed wires are inferred. Track availability still requires routing.
"""
from pathlib import Path
from collections import Counter,defaultdict
import csv,json,sys,hashlib

PITCH=570
def guide(a,b,terminal=False):
    x,y,l=a
    u,v,m=b
    assert sum(i!=j for i,j in zip(a,b))==1
    if m!=l:
        assert abs(m-l)==1
    else:
        assert l in [5,6,7] and (l==6)==(y==v)
    return (f'M{l}',f'M{m}',int(terminal),0,min(x,u),min(y,v),max(x,u)+PITCH,max(y,v)+PITCH)

def check(rows,ends):
    graph=defaultdict(set)
    wire=0
    vias=0
    for a,b,term,cong,x,y,u,v in rows:
        l,m=int(a[1:]),int(b[1:])
        assert cong==0 and all(p%PITCH==0 for p in (x,y,u,v))
        p=(x,y,l)
        q=(u-PITCH,v-PITCH,m)
        assert p!=q and q not in graph[p]
        graph[p].add(q);graph[q].add(p)
        wire+=abs(x-q[0])+abs(y-q[1])
        vias+=int(l!=m)
    seen=set()
    stack=[ends[0]]
    while stack:
        p=stack.pop()
        if p in seen:continue
        seen.add(p)
        stack.extend(graph[p]-seen)
    assert seen==set(graph) and len(seen)==len(rows)+1
    assert {k for k,v in graph.items() if len(v)==1}==set(ends)
    return wire,vias

def main(folder):
    grouped=defaultdict(list)
    with (folder/'original.tsv').open() as src:
        r=csv.reader(src,delimiter='\t')
        header=next(r)
        for net,l,v,*rest in r:
            grouped[net].append((l,v,*map(int,rest)))
    assert len(grouped)==31
    changes=[]
    selected={}
    usage=Counter()
    for net,data in grouped.items():
        ends=[(x,y,int(a[1:])) for a,b,t,c,x,y,u,v in data if t]
        assert len(ends)==(9 if net=='net1662' else 2)
        xs=sorted(x for x,_,_ in ends)
        assert len(xs)==len(set(xs))
        ys=sorted(y for _,y,_ in ends)
        if any(l==7 for x,y,l in ends):
            trunk=next(y for x,y,l in ends if l==7)
        else:
            middle=ys[len(ys)//2]
            trunk=min(set(ys),key=lambda y:(sum(abs(y-b) for b in ys),usage[y],abs(y-middle),y))
        usage[trunk]+=1
        new=[]
        for x,y,l in ends:
            last=6 if y==trunk else 7
            direction=1 if l<last else -1
            for i in range(l,last,direction):
                new.append(guide((x,y,i),(x,y,i+direction),i==l))
            if last==7:
                new.append(guide((x,y,7),(x,trunk,7)))
                new.append(guide((x,trunk,6),(x,trunk,7)))
        for a,b in zip(xs,xs[1:]):
            new.append(guide((a,trunk,6),(b,trunk,6)))
        assert sorted(g for g in data if g[2])==sorted(g for g in new if g[2])
        new_len,vias=check(new,ends)
        old_len=sum((u-x+v-y-2*PITCH) for l,m,_,_,x,y,u,v in data if l==m)
        old_cuts=sum(l!=m for l,m,*_ in data)
        assert old_len>=new_len,(net,old_len,new_len)
        changes.append(dict(net=net,pins=len(ends),prior_guide_nm=old_len,new_guide_nm=new_len,
                            prior_layer_changes=old_cuts,new_layer_changes=vias))
        selected[net]=new
    with (folder/'trial.tsv').open('w') as f:
        w=csv.writer(f,delimiter='\t',lineterminator='\n')
        w.writerow(header)
        for name,rows in selected.items():
            w.writerows((name,*g) for g in rows)
    summary=dict(signals=len(changes),terminal_count=sum(z['pins'] for z in changes),guides=sum(map(len,selected.values())),
                 totals={k:sum(row[k] for row in changes) for k in changes[0] if k not in ['net','pins']},
                 scope='Global cell centerline lengths on the changed nets only. No track-level legality or extraction.',
                 changes=changes)
    (folder/'delta.json').write_text(json.dumps(summary,indent=2)+'\n')
    print(summary['totals'],next(r for r in changes if r['net']=='net5214'))

if __name__=='__main__':main(Path(sys.argv[1]))
