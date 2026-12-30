"""Test a shorter path through exactly the same 24 buffers on edge A.

Run after the edge A capacity experiment. Only buffer-to-buffer connections
are eligible. Existing overfull edges receive no new load.
"""
from pathlib import Path
import csv,ctypes as ct,json,re,sys,tempfile,subprocess
import numpy as np
from edge_capacity import read,edges,measure
from edge_short import guide,check,PITCH

def all_edges(group,shape):
    result=np.zeros(shape,dtype=np.int16)
    for rows in group.values():
        for a,b,t,c,x,y,u,v in rows:
            if a!=b:continue
            k=int(a[1])-2
            assert 0<=k<=5
            x,y,u,v=[i//PITCH for i in (x,y,u,v)]
            if k%2:
                assert u==x+1
                result[k,y:v-1,x]+=1
            else:
                assert v==y+1
                result[k,y,x:u-1]+=1
    return result

def all_measure(group,init,spare):
    used=all_edges(group,spare.shape)
    return {f'M{k+2}':dict(new_overfull=int((used[k]>init[k]+spare[k]).sum()),
                            added_edges=int((used[k]>init[k]).sum())) for k in range(6)}

def lower_guide(a,b):
    if a[2]!=b[2] or a[2]>=5:return guide(a,b)
    x,y,l=a
    u,v,m=b
    assert (l in (2,4) and y==v and x!=u) or (l==3 and x==u and y!=v)
    return (f'M{l}',f'M{m}',0,0,min(x,u),min(y,v),max(x,u)+PITCH,max(y,v)+PITCH)

def run(d,out,fn,all_layers):
    lowest=2 if all_layers else 5
    edge_usage=all_edges if all_layers else edges
    assess=all_measure if all_layers else measure
    base=d/'holds'
    out.mkdir(exist_ok=True)
    nx,ny=1126,245
    n=nx*ny
    data=np.stack([np.fromfile((base if i<4 else d)/f'M{i}.bin',dtype='<i2').reshape(ny,nx,2) for i in range(lowest,8)])
    spare=np.maximum(0,(data[:,:,:,0]-data[:,:,:,1])//100).astype(np.int16)
    head,initial=read(base/'original.tsv')
    old=read(d/'capacity/original.tsv')[1]
    previous=read(d/'capacity/trial.tsv')[1]
    assert len(initial)==24 and not set(initial)&set(old)
    room=spare+edge_usage(old,spare.shape)-edge_usage(previous,spare.shape)
    assert room.min()>=0
    pins={}
    with (base/'endpoints.tsv').open() as f:
        for v in csv.DictReader(f,delimiter='\t'):
            pins[v['net'],v['dir']]=v
    order=[r.split()[-1] for r in (base/'targets.log').read_text().splitlines() if r.startswith('TARGET ')]
    assert set(order)==set(initial)
    chain=[pins[k,'OUTPUT']['inst'] for k in order]
    assert chain[1:]==[pins[k,'INPUT']['inst'] for k in order[:-1]]
    assert all(pins[k,'OUTPUT']['cell']=='BUFx2_ASAP7_75t_R' for k in order)
    assert pins[order[-1],'INPUT']['pin']=='wdata[82]'
    for c in ('TT','FF'):
        text=(base/(c+'.txt')).read_text()
        assert text.startswith('Startpoint: f_d[1106] ') and re.findall(r'(hold\d+)/Y ',text)==chain
    path=np.zeros(16000,dtype=np.int32)
    mask=np.zeros(n,dtype=np.uint8)
    def length(rows):
        return sum(u-x+min(v,ny*PITCH)-y-2*PITCH for a,b,t,c,x,y,u,v in rows if a==b)
    def code(x,y,l):return x//PITCH+(y//PITCH)*nx+(l-lowest)*n
    def point(k):return (k%nx*PITCH,k%n//nx*PITCH,k//n+lowest)
    changes=[]
    selected={}
    for k in sorted(order,key=lambda k:-length(initial[k])):
        orig=initial[k]
        inputs=pins[k,'OUTPUT'],pins[k,'INPUT']
        hp=sum(abs(int(inputs[0][a])-int(inputs[1][a])) for a in ('x','y'))
        final=orig
        ends=[(x,y,int(a[1:])) for a,b,t,c,x,y,u,v in orig if t]
        assert len(ends)==2
        room+=edge_usage({k:orig},spare.shape)
        if k!=order[-1] and length(orig)>hp*1.1:
            assert all(l==1 for x,y,l in ends)
            src,dst=[code(x,y,lowest) for x,y,l in ends]
            size=fn(nx,ny,room.ctypes.data,src,dst,mask.ctypes.data,path.ctypes.data,len(path))
            if size>1 and all(int(i)%n//nx<ny-1 for i in path[:size]):
                trace=[point(int(i)) for i in path[:size]]
                corners=[trace[0]]
                for a,b,c in zip(trace,trace[1:],trace[2:]):
                    if not (a[2]==b[2]==c[2]):corners.append(b)
                corners.append(trace[-1])
                trial=[guide((x,y,i),(x,y,i+1),i==1) for x,y,l in ends for i in range(1,lowest)]
                trial.extend(lower_guide(a,b) for a,b in zip(corners,corners[1:]))
                check(trial,ends)
                assert sorted(r for r in trial if r[2])==sorted(r for r in orig if r[2])
                if length(trial)*10<=length(orig)*9:
                    final=trial
        selected[k]=final
        room-=edge_usage({k:final},spare.shape)
        assert room.min()>=0
        changes.append(dict(net=k,driver=inputs[0]['inst'],sink=inputs[1]['inst'],pin_hpwl_nm=hp,
                            prior_nm=length(orig),candidate_nm=length(final),changed=final is not orig))
    delta=assess({**previous,**selected},edge_usage({**old,**initial},spare.shape),spare)
    assert all(x['new_overfull']==0 for x in delta.values())
    totals={a:sum(v[a] for v in changes) for a in ['pin_hpwl_nm','prior_nm','candidate_nm','changed']}
    report=dict(lowest_layer=lowest,scope='24 BUFx2 outputs in the f_d[1106] chain. Unchanged input port and final SRAM guide. No cell changes.',
                totals=totals,changes=sorted(changes,key=lambda x:order.index(x['net'])),combined_load=delta)
    (out/'delta.json').write_text(json.dumps(report,indent=2)+'\n')
    for name,group in [('original',initial),('trial',selected)]:
        with (out/(name+'.tsv')).open('w') as f:
            w=csv.writer(f,delimiter='\t',lineterminator='\n')
            w.writerow(head)
            for k in order:w.writerows((k,*r) for r in group[k])
    print('CHAIN',totals,delta)

if __name__=='__main__':
    with tempfile.TemporaryDirectory() as t:
        path=Path(t)/'route.so'
        all_layers='--all-layers' in sys.argv
        subprocess.run(['g++','-DALL_LAYERS='+str(int(all_layers)),'-O2','-std=c++17','-shared','-fPIC',str(Path(__file__).with_name('hold_path.cpp')),'-o',str(path)],check=True)
        fn=ct.CDLL(str(path)).grid_path
        fn.argtypes=[ct.c_int,ct.c_int,ct.c_void_p,ct.c_int,ct.c_int,ct.c_void_p,ct.c_void_p,ct.c_int]
        run(Path(sys.argv[1]),Path(sys.argv[2]),fn,all_layers)
