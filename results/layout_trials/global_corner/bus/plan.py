"""Shorten only buffer-to-buffer guides on setup-limited f_d bits. No cell changes."""
import csv,ctypes as ct,json,sys,subprocess,tempfile
from collections import defaultdict,Counter
from pathlib import Path
import numpy as np
from inputs import topology,timing,require
from hold_chain import all_edges,all_measure,lower_guide
from edge_short import check,guide,PITCH
from edge_capacity import read

NX,NY=1126,245
N=NX*NY
def norm(row):
    a,b,t,c,x,y,u,v=row
    return a,b,t,c,x,y,min(u,PITCH*NX),min(v,PITCH*NY)
def raw(row):
    a,b,t,c,x,y,u,v=row
    return a,b,t,c,x,y,641952 if u==PITCH*NX else u,139968 if v==PITCH*NY else v
def length(rows):
    return sum(u-x+v-y-2*PITCH for a,b,t,c,x,y,u,v in rows if a==b)
def count_vias(rows):
    return sum(a!=b for a,b,*_ in rows)
def cell(k):
    k=int(k)
    return (k%NX*PITCH,k%N//NX*PITCH,k//N+2)
def adjust(room,rows,value):
    for a,b,t,c,x,y,u,v in rows:
        if a!=b:continue
        i=int(a[1])-2
        assert 0<=i<6
        x,y,u,v=[z//PITCH for z in (x,y,u,v)]
        if i%2:
            assert u==x+1
            region=room[i,y:v-1,x]
        else:
            assert v==y+1
            region=room[i,y,x:u-1]
        region+=value
        if value<0:assert (region>=0).all()

def load_room(original):
    require(original/'grid.ok')
    d=original/'holds'
    data=np.stack([np.fromfile((d if i<4 else original)/f'M{i}.bin',dtype='<i2').reshape(NY,NX,2) for i in range(2,8)])
    spare=np.maximum(0,(data[:,:,:,0]-data[:,:,:,1])//100).astype(np.int16)
    room=spare.copy()
    for variant in ('capacity','fullchain'):
        h=original/variant
        require(h/'short.ok')
        for fn,sign in [('original.tsv',1),('trial.tsv',-1)]:
            for rows in read(h/fn)[1].values():adjust(room,rows,sign)
    return room

def scan(d,prior,out,func):
    require(d/'dump.ok')
    paths,links=topology(d)
    tt,ts,ti=timing(d/'before/sta','TT',paths)
    ff,fs,fi=timing(d/'before/sta','FF',paths)
    assert ti['guided_odb']==fi['guided_odb']
    bits=sorted([i for i in paths if min(tt[i]['max'],ff[i]['max'])<-300 and min(tt[i]['min'],ff[i]['min'])>100],
                key=lambda i:(min(tt[i]['max'],ff[i]['max']),i))
    assert bits and len(bits)<500
    nets={r['net']:i for i in bits for r in links[i][1:-1]}
    source=defaultdict(list)
    with (d/'outputs.tsv').open() as f:
        header=next(f)
        for row in f:
            k,*fields=row.split('\t')
            if k in nets:
                a,b,*xy=fields
                r=(a,b,*map(int,xy))
                assert raw(norm(r))==r
                source[k].append(norm(r))
    assert set(source)==set(nets)
    free=load_room(prior)
    room=free.copy()
    path=np.zeros(8192,dtype=np.int32)
    selected={}
    counters=Counter()
    gains=[]
    print('CHECKED',len(bits),len(source),'baseline hold min on target bits',min(ff[i]['min'] for i in bits),flush=True)
    for bit in bits:
        for k in sorted((r['net'] for r in links[bit][1:-1]),key=lambda k:-length(source[k])):
            orig=source[k]
            terms=[r for r in orig if r[2]]
            if len(terms)!=2 or any(r[0:2]!=('M1','M2') for r in terms):
                counters['access']+=1;continue
            a,b=[x//PITCH+NX*(y//PITCH) for *_,x,y,u,v in terms]
            assert a!=b
            wire,vias=length(orig),count_vias(orig)
            dist=PITCH*(abs(a%NX-b%NX)+abs(a//NX-b//NX))
            if wire<12000 or wire*9<dist*10:
                counters['short']+=1;continue
            adjust(room,orig,1)
            size=func(NX,NY,room.ctypes.data,a,b,wire//PITCH*10+(vias-2)*44,25000,path.ctypes.data,len(path))
            assert size!=-2
            final=orig
            if size>1:
                points=list(map(cell,path[:size]))
                bends=[points[0]]+[y for x,y,z in zip(points,points[1:],points[2:]) if x[2]!=y[2] or y[2]!=z[2]]+[points[-1]]
                trial=terms+[lower_guide(x,y) for x,y in zip(bends,bends[1:])]
                ends=[(r[4],r[5],1) for r in terms]
                new,nvia=check(trial,ends)
                assert new==length(trial) and nvia==count_vias(trial)
                if new*10<=wire*9 and nvia<=vias+4:
                    final=trial
                    selected[k]=trial
                    gains.append(dict(bit=bit,net=k,old_nm=wire,new_nm=new,old_vias=vias,new_vias=nvia))
                    counters['changed']+=1
                else:counters['low_gain']+=1
            elif size<0:counters['search_limit']+=1
            else:counters['no_route']+=1
            adjust(room,final,-1)
    assert selected and room.min()>=0 and sum(counters.values())==len(nets)
    initial={k:source[k] for k in selected}
    before=all_edges(initial,free.shape)
    assert np.array_equal(free+before-all_edges(selected,free.shape),room)
    cost=all_measure(selected,before,free)
    assert not any(x['new_overfull'] for x in cost.values())
    totals={k:sum(v[k] for v in gains) for k in ['old_nm','new_nm','old_vias','new_vias']}
    summary=dict(scope='M2 to M7 edge A input paths only. The 500 ps input delay is replaced by 200 ps in the common setup calculation. No changes to any netlist, buffer or timing constraint.',eligible_bits=len(bits),changed_bits=len(set(m['bit'] for m in gains)),candidate_nets=len(nets),counts=dict(counters),actual=totals,capacity=cost,guide_records=sum(map(len,selected.values())),changes=gains)
    out.mkdir(exist_ok=True,parents=True)
    for label,table in [('trial',selected),('original',initial)]:
        with (out/(label+'.tsv')).open('w') as f:
            f.write(header)
            w=csv.writer(f,delimiter='\t',lineterminator='\n')
            for name,rows in sorted(table.items()):
                w.writerows((name,*raw(row)) for row in rows)
    (out/'delta.json').write_text(json.dumps(summary,indent=2)+'\n')
    (out/'trace.log').write_text(''.join('TARGET '+name+'\n' for name in sorted(selected)))
    print('BUS_PLAN',len(bits),summary['changed_bits'],summary['guide_records'],totals,dict(counters),flush=True)

if __name__=='__main__':
    with tempfile.TemporaryDirectory() as t:
        so=Path(t)/'routing.so'
        subprocess.run(['g++','-O2','-std=c++17','-shared','-fPIC',str(Path(__file__).with_name('search.cpp')),'-o',str(so)],check=True)
        fn=ct.CDLL(str(so)).shorten
        fn.argtypes=[ct.c_int,ct.c_int,ct.c_void_p,ct.c_int,ct.c_int,ct.c_int,ct.c_int,ct.c_void_p,ct.c_int]
        scan(*map(Path,sys.argv[1:]),fn)
