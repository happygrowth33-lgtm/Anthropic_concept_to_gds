"""Shorten the clock trees terminating at SRAM inputs. Preserve every pin-access box."""
from pathlib import Path
from collections import defaultdict
import sys,ctypes as ct,subprocess,tempfile
from branch import *
from balance import NX,NY,cell,key,lower_guide,count_vias
N=NX*NY
def route(rows,room,fn,target,layer):
    # For horizontal M4 taps, the terminal is at the right-hand end.
    saved=taps(rows)
    ends=[]
    start=[]
    extra=[]
    for row in saved:
        a,b,t,c,x,y,u,v=row
        assert (a,b) in {('M1','M2'),('M4','M4'),('M4','M5')}
        ends.append((u-PITCH,y,int(a[1])))
        h=int(b[1])
        dest=max(h,layer)
        extra.extend((f'M{i}',f'M{i+1}',0,0,x,y,x+PITCH,y+PITCH) for i in range(h,dest))
        start.append(key(row)+(dest-layer)*N)
    check(rows,ends)
    assert len(set(start))==len(start)
    path=np.empty(8192,dtype=np.int32)
    mask=np.zeros(N,dtype=np.uint8)
    def loc(p):return cell(p+N*(layer-2))
    def dist(a,b):
        x,y,z=loc(a);u,v,w=loc(b)
        return abs(x-u)+abs(y-v)+abs(z-w)*1500
    root=min(start,key=lambda v:sum(dist(v,x) for x in start)) if target=='center' else start[target]
    touched={root};graph=defaultdict(set)
    while set(start)-touched:
        _,a,b=min((dist(a,b),a,b) for a in set(start)-touched for b in touched)
        n=fn(NX,NY,room[layer-2:].ctypes.data,a,b,mask.ctypes.data,path.ctypes.data,len(path))
        if n<2:return None
        for u,v in zip(path[:n-1].tolist(),path[1:n].tolist()):
            graph[u].add(v);graph[v].add(u)
            touched.add(u)
            if v in touched:break
    # Retain junctions. A three-way junction can include the tap itself.
    for k in sorted(graph):
        if k in start or len(graph[k])!=2:continue
        a,b=sorted(graph[k])
        if a//N==b//N==k//N:
            graph[a].remove(k);graph[b].remove(k)
            graph[a].add(b);graph[b].add(a)
            del graph[k]
    final=saved+extra
    for a,others in sorted(graph.items()):
        for b in sorted(others):
            if a<b:final.append(lower_guide(loc(a),loc(b)))
    try:check(final,ends)
    except AssertionError:return None
    if sorted(taps(final))!=sorted(saved):return None
    return final
def prepare(work,bus,prior,parent,out):
    require(parent/'short.ok')
    base=groups(parent/'ram_guides.tsv')
    assert len(base)==10
    room=room_for_bus(bus,prior)
    for step in [work/'balanced',work/'slew',work/'upper',parent]:
        for filename,sign in [('original',1),('trial',-1)]:
            for g in groups(step/(filename+'.tsv')).values():adjust(room,g,sign)
    assert room.min()>=0
    with tempfile.TemporaryDirectory() as d:
        fns={}
        for layer in [5,2]:
            dll=Path(d)/f'route_{layer}.so'
            subprocess.run(['g++',f'-DALL_LAYERS={int(layer==2)}','-O2','-std=c++17','-shared','-fPIC',
                str(Path(__file__).resolve().parents[3]/'hold_path.cpp'),'-o',str(dll)],check=True)
            fn=ct.CDLL(str(dll)).grid_path
            fn.argtypes=[ct.c_int,ct.c_int,ct.c_void_p,ct.c_int,ct.c_int,ct.c_void_p,ct.c_void_p,ct.c_int]
            fns[layer]=fn
        for mode in ['upper','short']:
            before=room.copy();old={};new={};summary=[]
            for idx in (1,2,3,7,6):
                k=f'clknet_leaf_{idx}_clk'
                rows=base[k];adjust(before,rows,1)
                candidates=[]
                for level,fn in fns.items():
                    if mode=='upper' and level==2:continue
                    for root in ['center',0,-1]:
                        choice=route(rows,before,fn,root,level)
                        if not choice:continue
                        used=all_edges({k:choice},room.shape)
                        if np.any(used>before):continue
                        lower=sum(length([r]) for r in choice if r[0] in ('M2','M3','M4','M5'))
                        metric=length(choice)+count_vias(choice)*650+0.5*lower
                        candidates.append((metric,choice))
                if not candidates:
                    print('NO_PLAN',k);adjust(before,rows,-1);continue
                best=min(candidates)[1]
                if length(best)>length(rows)+1000:
                    adjust(before,rows,-1);continue
                adjust(before,best,-1)
                old[k]=rows;new[k]=best
                summary.append([k,length(rows),length(best),count_vias(rows),count_vias(best)])
                print(mode,*summary[-1],flush=True)
            assert new
            used=all_edges(old,room.shape)
            cost=all_measure(new,used,room)
            assert not any(t['new_overfull'] for t in cost.values())
            assert np.array_equal(before,room+used-all_edges(new,room.shape))
            write_plan(out/mode,old,new,dict(source=sha(parent/'short.odb'),changes=summary,cost=cost))
if __name__=='__main__':prepare(*map(Path,sys.argv[1:]))
