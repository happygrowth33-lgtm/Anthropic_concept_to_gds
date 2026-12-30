"""Rebuild only signal trees driving TT slew violations, retaining their exact taps."""
from pathlib import Path
import sys,json,subprocess,tempfile,ctypes as ct,re
from collections import defaultdict,Counter
import numpy as np
from balance import (NX,NY,PITCH,cell,key,adjust,room_for_bus,groups,length,all_edges,all_measure,
                     lower_guide,count_vias,check,write_plan,require,sha,raw,pins,table)
N=NX*NY

def taps(group):
    return [r for r in group if r[2]]

def tree(fn,room,base):
    # Join the closer terminals first. Stop each added path at its first
    # contact with the partial tree. Preserve multi-sink collapsed terminals.
    terminals=taps(base)
    assert all(r[:2] in [('M1','M2'),('M7','M6'),('M7','M7')] for r in terminals)
    ends=[(r[4],r[7]-PITCH if r[0]==r[1] else r[5],int(r[0][1])) for r in terminals]
    if any(t[0]=='M7' for t in terminals):
        room=room.copy()
        for t in terminals:
            if t[0]=='M7':
                x=t[4]//PITCH
                lo=t[5]//PITCH
                assert t[7]==NY*PITCH
                room[5,max(0,lo-1):,x]=0
    start=[key(r)+(int(r[1][1])-2)*N for r in terminals]
    assert len(set(start))==len(start) and len(start) in (2,3)
    path=np.empty(8192,dtype=np.int32)
    mask=np.zeros(N,dtype=np.uint8)
    graph=defaultdict(set)
    def dist(a,b):
        return sum(abs(x-y) for x,y in zip(cell(a),cell(b)))
    root=min(start,key=lambda v:sum(dist(v,x) for x in start))
    touched={root}
    while set(start)-touched:
        _,a,b=min((dist(a,b),a,b) for a in set(start)-touched for b in touched)
        n=fn(NX,NY,room.ctypes.data,a,b,mask.ctypes.data,path.ctypes.data,len(path))
        if n<2:return None
        for u,v in zip(path[:n-1].tolist(),path[1:n].tolist()):
            graph[u].add(v);graph[v].add(u)
            touched.add(u)
            if v in touched:break
    # Coalesce wire segments only at collinear degree-2 points.
    for k in sorted(graph):
        if k in start or len(graph[k])!=2:continue
        a,b=sorted(graph[k])
        if a//N==b//N==k//N:
            graph[a].remove(k);graph[b].remove(k)
            graph[a].add(b);graph[b].add(a)
            del graph[k]
    final=terminals[:]
    ports={key(g)+5*N for g in terminals if g[:2]==('M7','M6')}
    for a,others in sorted(graph.items()):
        if a in ports:return None
        for b in sorted(others):
            if a<b:final.append(lower_guide(cell(a),cell(b)))
    check(final,ends)
    return final

def budget(bus,prior,base):
    space=room_for_bus(bus,prior)
    for tag,sign in [('original',1),('trial',-1)]:
        for rows in groups(base/(tag+'.tsv')).values():adjust(space,rows,sign)
    assert space.min()>=0
    return space

def build(work,bus,prior,q,fn):
    d=work/'inventory';base=work/'balanced'
    for f in [d/'ok',base/'short.ok',base/'sta/TT.ok',base/'sta/FF.ok']:require(f)
    assert not (q/'short.odb').exists()
    free=budget(bus,prior,base);room=free.copy()
    src=groups(d/'guides.tsv');terms=pins(d)
    viol={n:float(s) for n,s in re.findall(r'^GRT_OVER slew (\S+)\s+[\d.]+\s+([\d.]+)',(base/'sta/TT.log').read_text(),re.M)}
    order=defaultdict(list)
    for row in (d/'trace.log').read_text().splitlines():
        if row.startswith('TARGET slew '):
            _,_,name,k=row.split()
            order[k].append(name)
    assert set(viol)=={x for v in order.values() for x in v} and len(viol)==97 and len(order)==92
    assert not set(order)&(groups(base/'original.tsv').keys()|groups(base/'trial.tsv').keys())
    paths={r['net']:int(r['bit']) for r in table(base/'links.tsv')}
    ff={int(i):float(t) for t,i in re.findall(r'^BUS_SLACK min ([-\d.]+) f_d\[(\d+)\]',(base/'sta/FF.log').read_text(),re.M)}
    old={};new={};gains=[];skipped={}
    for k in sorted(order,key=lambda k:-max(viol[p] for p in order[k])):
        if k.startswith('clk'):
            skipped[k]='clock tree excluded'
            continue
        assert len(terms[k]) in (2,3) and not any('clkbuf' in t['inst'] for t in terms[k])
        before=src[k]
        if k in paths and ff[paths[k]]<100:
            skipped[k]='low hold reserve'
            continue
        adjust(room,before,1)
        after=tree(fn,room,before)
        if not after or length(before)-length(after)<6*PITCH:
            skipped[k]='no shorter tree within budget'
            adjust(room,before,-1)
            continue
        adjust(room,after,-1)
        old[k]=before;new[k]=after
        gains.append(dict(net=k,pins=order[k],tt_peak_ps=max(viol[p] for p in order[k]),bit=paths.get(k),
                    previous_hold_ps=ff[paths[k]] if k in paths else None,
                    before_nm=length(before),after_nm=length(after),old_vias=count_vias(before),new_vias=count_vias(after)))
        if len(new)%10==0:print('TREES',len(new),k,flush=True)
    used=all_edges(old,free.shape)
    assert np.array_equal(room,free+used-all_edges(new,free.shape)) and room.min()>=0
    cost=all_measure(new,used,free)
    assert not any(c['new_overfull'] for c in cost.values())
    totals=dict(nets=len(new),pins=sum(len(r['pins']) for r in gains),before_nm=sum(map(length,old.values())),
                after_nm=sum(map(length,new.values())),before_vias=sum(map(count_vias,old.values())),after_vias=sum(map(count_vias,new.values())))
    summary=dict(scope='Signal guides on balanced GRT checkpoint, exact terminal access retained. No detailed routing or signoff.',
                 source=sha(base/'short.odb'),totals=totals,gains=gains,skipped=skipped,cost=cost)
    write_plan(q,old,new,summary)
    print('SLEW_TRIAL',totals,Counter(skipped.values()))

if __name__=='__main__':
    with tempfile.TemporaryDirectory() as d:
        dll=Path(d)/'route.so'
        subprocess.run(['g++','-DALL_LAYERS=1','-O2','-std=c++17','-shared','-fPIC',str(Path(__file__).resolve().parents[2]/'hold_path.cpp'),'-o',str(dll)],check=True)
        fn=ct.CDLL(str(dll)).grid_path
        fn.argtypes=[ct.c_int,ct.c_int,ct.c_void_p,ct.c_int,ct.c_int,ct.c_void_p,ct.c_void_p,ct.c_int]
        build(*map(Path,sys.argv[1:]),fn)
