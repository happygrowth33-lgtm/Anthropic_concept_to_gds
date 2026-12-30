"""Plan isolated CUGR guide alternatives on the hbf_dat v4 checkpoint.
Use the directional resource table exported by export.tcl. No resizing or placement.
"""
from collections import Counter,defaultdict
from pathlib import Path
import argparse
import csv
import ctypes as ct
import hashlib
import json
import numpy as np
import re

HERE = Path(__file__).resolve().parent
P = 570
NX,NY = 368,1409
COUNT = NX*NY
XMAX,YMAX = 209952,803520
HEADER = 'net\tlayer\tvia_layer\tterminal\tcongested\tx1\ty1\tx2\ty2\n'


def digest(p):
    with p.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def read_rows(p):
    grouped=defaultdict(list)
    with p.open() as f:
        assert next(f)==HEADER
        for key,a,b,*v in csv.reader(f,delimiter='\t'):
            grouped[key].append((int(a[1:]),int(b[1:]),*map(int,v)))
    return grouped


def write_rows(p,group):
    with p.open('w') as f:
        f.write(HEADER)
        for key,rows in sorted(group.items()):
            for a,b,*v in rows:
                f.write('\t'.join(map(str,[key,f'M{a}',f'M{b}',*v]))+'\n')


def point(u):
    return u%NX,u%COUNT//NX,u//COUNT+4


def tracks(rows):
    """All unit-length edges, including partial last cells and layers 2 and 3."""
    unit=set()
    for a,b,t,c,x,y,h,v in rows:
        assert not c and x%P==y%P==0
        assert 0<=x<h<=XMAX and 0<=y<v<=YMAX
        assert (h%P==0 or h==XMAX) and (v%P==0 or v==YMAX)
        x,y=x//P,y//P
        h,v=min(h//P,NX)-1,min(v//P,NY)-1
        if a!=b:
            assert b==a+1 and (x,y)==(h,v)
            continue
        assert (a%2==0 and y==v and x<h) or (a%2==1 and x==h and y<v)
        start=(a-4)*COUNT+x+y*NX
        step=1 if a%2==0 else NX
        for code in range(start,start+(h-x)+(v-y)*NX,step):
            assert code not in unit,('repeated edge',code)
            unit.add(code)
    return unit


def wire(a,b,term=0):
    x,y,l=a
    u,v,m=b
    assert sum(i!=j for i,j in zip(a,b))==1
    assert l==m or abs(l-m)==1
    h=max(x,u)+1
    k=max(y,v)+1
    return (min(l,m),max(l,m),term,0,min(x,u)*P,min(y,v)*P,
            XMAX if h==NX else h*P,YMAX if k==NY else k*P)


def encode(graph,terminals):
    rows=[]
    # Split straight runs at junctions. Retain each original M1/M2 connection.
    for x,y in sorted(terminals):
        for z in (1,2,3):
            rows.append(wire((x,y,z),(x,y,z+1),int(z==1)))
    def corner(k):
        if len(graph[k])!=2 or k in terminals.values():
            return True
        p,q=graph[k]
        return p//COUNT!=k//COUNT or q//COUNT!=k//COUNT
    for k in sorted(graph):
        if not corner(k):continue
        for nxt in sorted(graph[k]):
            if nxt<k:continue
            prev=k
            while not corner(nxt):
                prev,nxt=nxt,next(iter(graph[nxt]-{prev}))
            assert k<nxt
            rows.append(wire(point(k),point(nxt)))
    return rows


def check_tree(guides,ends):
    adj=defaultdict(set)
    for a,b,t,c,l,d,r,u in guides:
        x,y=l//P,d//P
        v,w=min(r//P,NX)-1,min(u//P,NY)-1
        s,q=(x,y,a),(v,w,b)
        assert s!=q and s not in adj[q] and not c
        adj[s].add(q)
        adj[q].add(s)
    seen=set()
    stack=[next(iter(adj))]
    while stack:
        n=stack.pop()
        if n in seen:continue
        seen.add(n)
        stack.extend(adj[n]-seen)
    assert len(seen)==len(adj)==len(guides)+1
    assert {p for p,a in adj.items() if len(a)==1}=={(x,y,1) for x,y in ends}


def load_grid(src):
    log=(src/'run.log').read_text()
    assert 'GRID_SIZE hbf_dat 368 1409 209952 803520' in log and 'GRID_READY hbf_dat' in log
    d=np.stack([np.fromfile(src/f'M{i}.bin',dtype='<i2').reshape((NY,NX,2)) for i in range(2,8)])
    capacity=d[:,:,:,0].copy().ravel()
    use=d[:,:,:,1].copy().ravel()
    assert np.all(capacity>=0) and np.all(use>=0)
    return capacity,use


def read_masks():
    # A GCell touching the interior of a RAM may not take a new lateral M4 track.
    mask=np.zeros((NY,NX),dtype=np.uint8)
    blocks=[]
    for line in (HERE.parent/'measured/verify.log').read_text().splitlines():
        if not line.startswith('MACRO '):continue
        x,y,u,v=map(int,line.split()[3:7])
        mask[y//P:(v+P-1)//P,x//P:(u+P-1)//P]=1
        blocks.append((x,y,u,v))
    assert len(blocks)==11 and (108432,110160,209088,276048) in blocks
    return mask.ravel()


def prepare(src):
    old=read_rows(src/'original.tsv')
    marker=set((HERE/'marker_nets.txt').read_text().splitlines())
    slew=list(dict.fromkeys(r.split('\t')[1] for r in (src/'slew.tsv').read_text().splitlines()))
    assert len(slew)==46 and len(marker)==34 and not marker.intersection(slew)
    assert set(old)==marker.union(slew)
    return old,slew,marker


def terms(data):
    return {(x//P,y//P):x//P+(y//P)*NX for a,b,t,c,x,y,u,v in data if t}


def metric(rows):
    return len(tracks(rows)),sum(a!=b for a,b,*_ in rows)


def plan(src,out,lib,mode,via_cost,revisit=False):
    out.mkdir(exist_ok=True)
    old,slew,markers=prepare(src)
    cap,use=load_grid(src)
    ok=read_masks()
    # Native solver has only M4-M7. Index zero is the first M4 cell.
    ceiling=np.maximum(cap,use)
    room=((ceiling-use)//100).astype(np.int16)
    free=room[2*COUNT:]
    fn=ct.CDLL(str(lib.resolve())).path
    fn.argtypes=[ct.c_int,ct.c_int]+[ct.c_void_p]*4+[ct.c_int]*6+[ct.c_void_p,ct.c_int]
    fn.restype=ct.c_int
    result=np.zeros(8192,dtype=np.int32)
    penalty=np.zeros(4*COUNT,dtype=np.uint8)
    # Penalize the observed SRAM edge and the M6 corridor near all 14 shorts.
    pp=penalty.reshape((4,NY,NX))
    pp[:,300:405,189:193]=16
    pp[2,300:405,189:193]=70
    full=(use[2*COUNT:]>cap[2*COUNT:]) | (cap[2*COUNT:]==0)
    penalty[full]=np.maximum(penalty[full],12)
    chosen={}
    reasons=Counter()
    def attempt(key):
        initial=old[key]
        flags=[r for r in initial if r[2]]
        if any(x[0]!=1 for x in flags):
            reasons['M4_access']+=1
            return
        links=terms(initial)
        assert len(links)==len(flags)>=2
        # Keep all endpoints in their original global cells. Never create
        # new wire demand in a macro-blocked M4 cell.
        before=tracks(initial)
        high=np.fromiter((u for u in before if u>=0),dtype=np.int32)
        free[high]+=1
        outflow=np.zeros(4*COUNT,dtype=np.uint8)
        graph=defaultdict(set)
        todo=sorted(links.values())
        start=todo.pop(0)
        outflow[start]=1
        graph[start]
        complete=True
        while todo:
            xs=[u%NX for u in graph]
            ys=[u%COUNT//NX for u in graph]
            source=min(todo,key=lambda n:min(abs(n%NX-k%NX)+abs(n//NX-k%COUNT//NX) for k in graph))
            todo.remove(source)
            if outflow[source]:continue
            size=fn(NX,NY,free.ctypes.data,ok.ctypes.data,penalty.ctypes.data,
                    outflow.ctypes.data,source,min(xs),min(ys),max(xs),max(ys),
                    via_cost,result.ctypes.data,len(result))
            if size<2:
                complete=False
                break
            path=list(map(int,result[:size]))
            assert path[-1]==source and outflow[path[0]]
            for u,v in zip(path,path[1:]):
                assert not outflow[v]
                graph[u].add(v)
                graph[v].add(u)
                outflow[v]=1
        free[high]-=1
        if not complete:
            reasons['no_path']+=1
            return
        trial=encode(graph,links)
        assert sorted(r for r in trial if r[2])==sorted(flags)
        check_tree(trial,links)
        after=tracks(trial)
        before_v,after_v=metric(initial)[1],metric(trial)[1]
        # Require a physical saving, with no additional vias or track length.
        if len(after)>len(before) or after_v>before_v or (len(after),after_v)==(len(before),before_v):
            reasons['cost']+=1
            return
        add=after-before
        if any(free[v]<1 or cap[v+2*COUNT]==0 for v in add):
            reasons['blocked']+=1
            return
        def hot(code):
            x,y,z=point(code)
            return 189<=x<=192 and 300<=y<405 and z==6
        if sum(map(hot,after))>sum(map(hot,before)):
            reasons['M6_pressure']+=1
            return
        free[high]+=1
        free[list(after)]-=1
        assert np.min(free[list(after)],initial=0)>=0
        chosen[key]=trial
    def rank(k):
        return -sum(use[e+2*COUNT]>cap[e+2*COUNT] for e in tracks(old[k])),-len(old[k]),k
    order=sorted(markers,key=rank)
    if mode=='slew':order=slew+order
    elif mode=='markers':order+=slew
    else:raise ValueError(mode)
    for k in order:attempt(k)
    if revisit:
        # Keep accepted changes and reuse released track space for rejected routes.
        for price, local in [(18,200),(35,120),(11,70)]:
            via_cost=price
            reasons.clear()
            pp[2,300:405,189:193]=local
            for k in order:
                if k not in chosen:attempt(k)
    write_rows(out/'original.tsv',{k:old[k] for k in chosen})
    write_rows(out/'trial.tsv',chosen)
    print('planned',len(chosen),'slew',len(set(slew)&set(chosen)),'markers',len(set(markers)&set(chosen)),dict(reasons))
    for label in (slew,markers):
        for which in (old,chosen):
            print('  wire/vias',np.sum([metric(which[k]) for k in label if k in chosen],axis=0))
    return chosen


if __name__=='__main__':
    if not __debug__:raise ValueError('requires assertions')
    p=argparse.ArgumentParser(description=__doc__)
    for k in ('src','out','lib'):p.add_argument(k,type=Path)
    p.add_argument('--mode',choices=['markers','slew'],default='slew')
    p.add_argument('--via-cost',type=int,default=45)
    p.add_argument('--revisit',action='store_true')
    plan(**vars(p.parse_args()))
