"""Reprice a guide trial using the original CUGR grid.

Usage: python3 edge_capacity.py INPUT_DIRECTORY OUTPUT_DIRECTORY
All capacities are directional edge estimates. Retain any original overflow
as a ceiling, and count a full track on each traversed preferred edge. This
is a trial, not a new global-router run or an analysis of detailed access.
"""
from collections import Counter,defaultdict
from pathlib import Path
import ctypes as ct
import tempfile
import subprocess
import json,csv,sys,re,hashlib
import numpy as np
from edge_short import guide,check,PITCH

def read(p):
    result=defaultdict(list)
    with p.open() as src:
        it=csv.reader(src,delimiter='\t')
        head=next(it)
        for name,a,b,*v in it:
            result[name].append((a,b,*map(int,v)))
    return head,result

def edges(group,shape):
    arr=np.zeros(shape,dtype=np.int16)
    for data in group.values():
        for a,b,t,_,x,y,u,v in data:
            if a!=b or a not in ('M5','M6','M7'):continue
            k=int(a[1])-5
            x,y,u,v=[z//PITCH for z in (x,y,u,v)]
            assert (k==1 and v-y==1) or (k!=1 and u-x==1)
            arr[k,y:v-(k!=1),x:u-(k==1)]+=1
    return arr

def measure(group,initial,spare):
    load=edges(group,spare.shape)
    extra=np.maximum(0,load-initial-spare)
    return {f'M{l+5}':dict(new_overfull=int((extra[l]>0).sum()),excess_tracks=int(extra[l].sum()),
                            added_edges=int((load[l]>initial[l]).sum())) for l in range(3)}

def main(folder,out,fn):
    out.mkdir(exist_ok=True,parents=True)
    block,*shape=re.search(r'GRID_SIZE (npu_edge_[ab]) (\d+) (\d+) (\d+) (\d+)',(folder/'grid.log').read_text()).groups()
    is_a=block=='npu_edge_a'
    nx,ny,xmax,ymax=map(int,shape)
    assert (nx,ny)==(1126,245 if is_a else 401)
    data=np.stack([np.fromfile(folder/f'M{i}.bin',dtype='<i2').reshape(ny,nx,2) for i in (5,6,7)])
    spare=np.maximum(0,(data[:,:,:,0]-data[:,:,:,1])//100).astype(np.int16)
    head,baseline=read(folder/'original.tsv')
    if is_a:
        # The last grid row is 888 nm high. Normalize that row during graph
        # construction, then restore its exact edge for the database.
        from collections import Counter
        with (folder/'endpoints.tsv').open() as f:
            pins=Counter(x['net'] for x in csv.DictReader(f,delimiter='\t'))
        def eligible(name,rows):
            tagged=[row for row in rows if row[2]]
            return (len(tagged)==pins[name] and not name.startswith('clk')
                    and all(row[0]=='M1' for row in tagged))
        baseline={name:[(*row[:-1],min(ny*PITCH,row[-1])) for row in rows]
                  for name,rows in baseline.items() if eligible(name,rows)}
        assert len(baseline)==140
        fast=baseline
    else:
        fast=read(folder/'trial.tsv')[1]
        assert len(fast)==31 and set(fast)==set(baseline)
    original=edges(baseline,spare.shape)
    # Remove and replace one selected tree at a time. Every net initially
    # retains its own directional budget, even when its old guide was full.
    room=spare.copy()
    selected={}
    details=[]
    forbidden=np.zeros(nx*ny,dtype=np.uint8)
    paths=np.zeros(16000,dtype=np.int32)
    n=nx*ny
    def code(x,y,l):return x//PITCH+(y//PITCH)*nx+(l-5)*n
    def point(code):return ((code%nx)*PITCH,(code%n//nx)*PITCH,code//n+5)
    def length(rows):return sum(u-x+v-y-1140 for a,b,t,c,x,y,u,v in rows if a==b)
    # Tackle high-fanout trees first, then nets in descending measured slew.
    order=list(dict.fromkeys(x.split()[-1] for x in (folder/'trace.log').read_text().splitlines() if x.startswith('TARGET ')))
    if is_a:order=[n for n in order if n in baseline]
    assert set(order)==set(baseline)
    for name in sorted(order,key=lambda k:k!='net1662'):
        orig=baseline[name]
        terminals=[(x,y,int(a[1])) for a,b,t,c,x,y,u,v in orig if t]
        room+=edges({name:orig},spare.shape)
        assert (len(terminals) in (2,3) if is_a else len(terminals)==(9 if name=='net1662' else 2))
        # Start from the exact access guides of every cell and port.
        forbidden.fill(0)
        lifts=[]
        nodes=[]
        for x,y,l in terminals:
            stop=5 if l<5 else 6
            sign=1 if l<5 else -1
            for j in range(l,stop,sign):
                lifts.append(guide((x,y,j),(x,y,j+sign),j==l))
            nodes.append(code(x,y,stop))
            if l==7:forbidden[nodes[-1]%n]=1
        tree={nodes[0]}
        segments=set()
        pending=set(nodes[1:])
        while pending:
            def score(p):
                a,b=point(p[0]),point(p[1])
                return (abs(a[0]-b[0])+abs(a[1]-b[1]),p)
            src,dst=min(((s,d) for s in pending for d in tree),key=score)
            count=fn(nx,ny,room.ctypes.data,src,dst,forbidden.ctypes.data,paths.ctypes.data,len(paths))
            if count<=0:break
            chain=list(map(int,paths[:count]))
            for u,v in zip(chain,chain[1:]):
                segments.add(tuple(sorted((u,v))))
                tree.add(u)
                if v in tree:break
            tree.add(src)
            pending-=tree
        if pending:
            final=orig
        else:
            # Coalesce straight runs between junctions, never across a branch.
            neighbors=defaultdict(set)
            for a,b in segments:
                neighbors[a].add(b)
                neighbors[b].add(a)
            for k in sorted(neighbors):
                if k in nodes or len(neighbors[k])!=2:continue
                a,b=sorted(neighbors[k])
                if not (a//n==k//n==b//n):continue
                assert a<k<b
                neighbors[a].remove(k);neighbors[b].remove(k)
                neighbors[a].add(b);neighbors[b].add(a)
                neighbors[k].clear()
            final=lifts+[guide(point(a),point(b)) for a in sorted(neighbors) for b in sorted(neighbors[a]) if a<b]
            assert sorted(r for r in orig if r[2])==sorted(r for r in final if r[2])
            check(final,terminals)
            if is_a and (length(final)*10>length(orig)*9 or any(x[6]==nx*PITCH for x in final)):
                final=orig
        room-=edges({name:final},spare.shape)
        assert room.min()>=0
        selected[name]=final
        details.append(dict(net=name,kept_original=final is orig,prior_nm=length(orig),short_nm=length(fast[name]),
                            capacity_nm=length(final),layer_changes=sum(a!=b for a,b,*_ in final)))
    report=dict(scope='Full tracks on M5/M6/M7 preferred edges. Original guides removed on changed edges only. '
                'No change to existing excess is counted as a new failure. Via capacity, terminal detail and lower layers require routing.',
                baseline_grid={f'M{i+5}':dict(overfull_cells=int((arr[:,:,1]>arr[:,:,0]+1).sum())) for i,arr in enumerate(data)},
                first=measure(fast,original,spare),revised=measure(selected,original,spare),
                totals={k:sum(row[k] for row in details) for k in ('prior_nm','short_nm','capacity_nm','layer_changes','kept_original')},
                changes=details)
    assert not sum(v['new_overfull'] for v in report['revised'].values())
    with (out/'trial.tsv').open('w') as f:
        w=csv.writer(f,delimiter='\t',lineterminator='\n')
        w.writerow(head)
        for name,rows in sorted(selected.items()):
            w.writerows((name,*r[:-1],ymax if is_a and r[-1]==ny*PITCH else r[-1]) for r in rows)
    report['guides']=sum(len(v) for v in selected.values())
    report['block']=block
    if is_a:
        del report['first']
        report['selection']='140 signal nets with matched M1 terminal counts. Clock, external ports and one collapsed guide untouched.'
        for item in details:item.pop('short_nm')
        report['totals'].pop('short_nm')
    (out/'delta.json').write_text(json.dumps(report,indent=2)+'\n')
    print('GUIDE_COST',report['totals'],report['guides'],report.get('first'),report['revised'],flush=True)

if __name__=='__main__':
    with tempfile.TemporaryDirectory() as t:
        binary=Path(t)/'route.so'
        subprocess.run(['g++','-O2','-std=c++17','-shared','-fPIC',str(Path(__file__).with_name('grid_path.cpp')),'-o',str(binary)],check=True)
        f=ct.CDLL(str(binary)).grid_path
        f.argtypes=[ct.c_int,ct.c_int,ct.c_void_p,ct.c_int,ct.c_int,ct.c_void_p,ct.c_void_p,ct.c_int]
        f.restype=ct.c_int
        main(Path(sys.argv[1]),Path(sys.argv[2]),f)
