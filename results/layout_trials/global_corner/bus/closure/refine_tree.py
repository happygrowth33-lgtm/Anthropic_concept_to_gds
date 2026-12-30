"""Second routing experiment. Keep the slew-trial DB separate and compare the clock tree."""
from pathlib import Path
import sys,json,subprocess,tempfile,ctypes as ct
from collections import defaultdict,Counter
import numpy as np
from balance import (NX,NY,PITCH,cell,key,adjust,groups,length,all_edges,all_measure,
                     lower_guide,count_vias,check,write_plan,require,sha,pins)
from slew import budget,tree,taps
N=NX*NY
CLOCK='clknet_1_0_0_clk_regs'

def clock_tree(fn,room,rows):
    terms=taps(rows)
    assert len(terms)==5 and all(r[:2]==('M1','M2') for r in terms)
    start=list(map(key,terms))
    fixed=set(start)
    assert len(fixed)==5
    path=np.empty(8192,dtype=np.int32);mask=np.zeros(N,dtype=np.uint8)
    graph=defaultdict(set)
    def dist(a,b):
        return sum(abs(x-y) for x,y in zip(cell(a),cell(b)))
    root=min(start,key=lambda v:sum(dist(v,x) for x in start))
    touched={root}
    while fixed-touched:
        _,a,b=min((dist(a,b),a,b) for a in fixed-touched for b in touched)
        n=fn(NX,NY,room.ctypes.data,a,b,mask.ctypes.data,path.ctypes.data,len(path))
        assert n>1
        for u,v in zip(path[:n-1].tolist(),path[1:n].tolist()):
            graph[u].add(v);graph[v].add(u);touched.add(u)
            if v in touched:break
    for k in sorted(graph):
        if k in fixed or len(graph[k])!=2:continue
        a,b=sorted(graph[k])
        if a//N==b//N==k//N:
            graph[a].remove(k);graph[b].remove(k)
            graph[a].add(b);graph[b].add(a);del graph[k]
    final=terms+[lower_guide(cell(a),cell(b)) for a,vs in sorted(graph.items()) for b in sorted(vs) if a<b]
    check(final,[(r[4],r[5],1) for r in terms])
    return final

def build(work,bus,prior,out,fn):
    prev=work/'slew'
    for f in [prev/'short.ok',prev/'sta/TT.ok',prev/'sta/FF.ok']:require(f)
    src=groups(work/'inventory/guides.tsv');src.update(groups(prev/'trial.tsv'))
    free=budget(bus,prior,work/'balanced')
    for tag,sign in [('original',1),('trial',-1)]:
        for rows in groups(prev/(tag+'.tsv')).values():adjust(free,rows,sign)
    targets=['net41144','net41096','net41067','net41127',CLOCK]
    assert sorted({r['inst'] for r in pins(work/'inventory')[CLOCK]})==sorted(
        ['clkbuf_1_0_0_clk_regs']+['clkbuf_3_%d_0_clk_regs'%k for k in range(4)])
    old={k:src[k] for k in targets}
    used=all_edges(old,free.shape)
    room=free+used;new={};report=[]
    for k in targets:
        if k==CLOCK:
            space=room.copy();space[:2]=0
            after=clock_tree(fn,space,old[k])
        else:
            space=room.copy();space[:4]=0
            after=tree(fn,space,old[k])
        assert after and sorted(taps(old[k]))==sorted(taps(after))
        new[k]=after;adjust(room,after,-1)
        report.append(dict(net=k,old_nm=length(old[k]),new_nm=length(after),old_vias=count_vias(old[k]),new_vias=count_vias(after)))
        print('TREE',report[-1],flush=True)
    cost=all_measure(new,used,free)
    assert np.array_equal(room,free+used-all_edges(new,free.shape)) and room.min()>=0
    assert not any(c['new_overfull'] for c in cost.values())
    write_plan(out,old,new,dict(scope='Private alternate clock and four signal guides, all terminal boxes retained.',
               source=sha(prev/'short.odb'),report=report,cost=cost))

if __name__=='__main__':
    with tempfile.TemporaryDirectory() as d:
        dll=Path(d)/'route.so'
        subprocess.run(['g++','-DALL_LAYERS=1','-O2','-std=c++17','-shared','-fPIC',str(Path(__file__).resolve().parents[2]/'hold_path.cpp'),'-o',str(dll)],check=True)
        fn=ct.CDLL(str(dll)).grid_path
        fn.argtypes=[ct.c_int,ct.c_int,ct.c_void_p,ct.c_int,ct.c_int,ct.c_void_p,ct.c_void_p,ct.c_int]
        build(*map(Path,sys.argv[1:]),fn)
