"""Plan incremental setup and hold changes on a private copy of edge A."""
import csv,ctypes as ct,json,math,sys,subprocess,tempfile,re
from collections import Counter,defaultdict
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from inputs import sha,require,topology,timing
from plan import (check,NX,NY,PITCH,cell,norm,raw,length,count_vias,load_room,all_edges,
                  all_measure,adjust,lower_guide)
from shortcut import BUF,model_lib
from verify import groups

def room_for_bus(bus,prior):
    free=load_room(prior)
    for m in ('trim','hold','controls'):
        folder=bus/m
        require(folder/'short.ok')
        for tag,sign in [('original',1),('trial',-1)]:
            for rows in groups(folder/(tag+'.tsv')).values():adjust(free,rows,sign)
    return free

def table(path):
    with path.open() as f:return list(csv.DictReader(f,delimiter='\t'))

def pins(folder):
    result=defaultdict(list)
    for row in table(folder/'pins.tsv'):
        for k in ('x','y','x1','x2','y1','y2'):row[k]=int(row[k])
        result[row['net']].append(row)
    return result

def ref_box(row,point):
    a,b,t,c,x,y,u,v=raw(row)
    return (t and not c and a=='M1' and b=='M2' and x<=point[0]<u and y<=point[1]<v)

def access(rows,pin):
    # Use the actual M1 metal if the average of a multi-finger pin is in
    # the neighboring bin. The selected guide already belongs to this net.
    x,y=pin['x'],pin['y']
    choices=[(x,y)]
    if pin['cell']==BUF and pin['pin']=='Y':
        assert (pin['x2']-pin['x1'],pin['y2']-pin['y1'])==(107,216)
        choices.extend([(pin['x1']+50,pin['y1']+9),(pin['x1']+50,pin['y2']-9)])
    if pin['cell']==BUF and pin['pin']=='A':
        choices.extend([(x,pin['y1']+9),(x,pin['y2']-9)])
    for pt in choices:
        found=[t for t in rows if ref_box(t,pt)]
        if len(found)==1:return found[0]
    return None

def access_at(x,y):
    u,v=x//PITCH*PITCH,y//PITCH*PITCH
    return ('M1','M2',1,0,u,v,u+PITCH,v+PITCH)

def key(t):return t[4]//PITCH+NX*(t[5]//PITCH)

def route(room,fn,first,last,cost=680,steps=20000):
    path=np.zeros(8192,dtype=np.int32)
    if key(first)==key(last):return None
    n=fn(NX,NY,room.ctypes.data,key(first),key(last),cost,steps,path.ctypes.data,len(path))
    if n<=1:return None
    pts=list(map(cell,path[:n]))
    bends=[pts[0]]+[y for x,y,z in zip(pts,pts[1:],pts[2:]) if x[2]!=y[2] or y[2]!=z[2]]+[pts[-1]]
    routes=[first,last]+[lower_guide(x,y) for x,y in zip(bends,bends[1:])]
    length_nm,via=check(routes,[(r[4],r[5],1) for r in (first,last)])
    if not length_nm or via<2:return None
    return routes

def floorplan(d,prev):
    # Rows and occupied rectangles are read from the same reopened checkpoint.
    usable=np.zeros((520,11890),dtype=np.bool_)
    mx=np.zeros_like(usable)
    for line in (d/'rows.tsv').read_text().splitlines():
        o,*nums=line.split('\t')
        a,b,x,y,u,v=map(int,nums)
        assert (a,b)==(54,270) and o in ('R0','MX') and (v-y)==b
        assert not (x%54 or u%54 or y%270)
        usable[y//270,x//54:u//54]=True
        mx[y//270,x//54:u//54]=o=='MX'
    dims={}
    for line in (d/'masters.tsv').read_text().splitlines():
        m,w,h,macro=line.split('\t')
        dims[m]=int(w),int(h)
    assert dims[BUF]==(270,270)
    for row in (prev/'after-cells.tsv').read_text().splitlines():
        name,m,o,x,y,_=row.split('\t')
        x,y=int(x),int(y)
        w,h=dims[m]
        assert o in ('R0','MX','MY','R180')
        usable[y//270:(y+h+269)//270,x//54:(x+w+53)//54]=False
    return usable,mx

def slots(grid,src,dst,used,radius=9000):
    usable,mx=grid
    x=(src['x']+dst['x'])//2
    y=(src['y']+dst['y'])//2
    lo=max(0,(x-radius)//54)
    top=max(0,(y-radius)//270)
    cut=usable[top:(y+radius)//270,lo:(x+radius)//54]
    where=np.lib.stride_tricks.sliding_window_view(cut,5,axis=1).all(axis=-1)
    yy,xx=np.nonzero(where)
    proposals={}
    for j,k in zip(yy+top,xx+lo):
        j,k=int(j),int(k)
        a,b=k*54,j*270
        ax,ay=a+36,b+135
        p,q=access_at(ax,ay),access_at(a+243,ay)
        if p!=q or key(p) in used:continue
        # Avoid a single unused site immediately beside the new cell.
        if k>=2 and usable[j,k-1] and not usable[j,k-2]:continue
        if usable[j,k+5] and not usable[j,k+6]:continue
        score=abs(a+135-x)+abs(ay-y)
        if score>radius:continue
        option=(score,j,k,p)
        if key(p) not in proposals or proposals[key(p)]>option:proposals[key(p)]=option
    return sorted(proposals.values())

def delay(room,fn,grid,taken,src,dst,entry,end,n):
    # Each repeater lies in a distinct bin. Reject placements without routes.
    avail,mx=grid
    avoid=taken|{key(entry),key(end)}
    for span in [4500,9000,18000,32000]:
        rows=slots(grid,src,dst,avoid,span)
        chosen=[];links=[]
        first=entry
        while rows and len(chosen)<n:
            rows.sort(key=lambda z:(z[0]+abs(z[3][4]-first[4])+abs(z[3][5]-first[5]),z[1],z[2]))
            score,j,k,box=rows.pop(0)
            if not avail[j,k:k+5].all():continue
            if any(j==y and abs(k-x)<7 for y,x in chosen):continue
            trial=route(room,fn,first,box)
            if not trial:continue
            if len(chosen)==n-1:
                adjust(room,trial,-1)
                tail=route(room,fn,box,end,1000)
                if not tail:
                    adjust(room,trial,1)
                    continue
                adjust(room,tail,-1);links.extend([trial,tail])
            else:adjust(room,trial,-1);links.append(trial)
            chosen.append((j,k));first=box
        if len(links)==n+1:
            selected=[]
            for j,k in chosen:
                assert avail[j,k:k+5].all()
                avail[j,k:k+5]=False
                taken.add(key(access_at(k*54+36,j*270+135)))
                selected.append((k*54,j*270,'MX' if mx[j,k] else 'R0'))
            return selected,links
        for rows in links:adjust(room,rows,1)
    return None,None

def write_plan(dest,old,new,summary):
    dest.mkdir(parents=True,exist_ok=True)
    assert not (dest/'short.odb').exists()
    for name,items in [('original',old),('trial',new)]:
        with (dest/(name+'.tsv')).open('w') as f:
            w=csv.writer(f,delimiter='\t',lineterminator='\n')
            w.writerow('net layer via_layer terminal congested x1 y1 x2 y2'.split())
            for k,group in sorted(items.items()):w.writerows((k,*raw(r)) for r in group)
    (dest/'trace.log').write_text(''.join('TARGET '+n+'\n' for n in sorted(new)))
    (dest/'delta.json').write_text(json.dumps(summary,indent=2)+'\n')

def setup(group,nets,lead,tail,lane,old,new,room,fn):
    def pin(k,mode):
        hits=[p for p in nets[k] if p['dir']==mode]
        assert len(hits)==1 and len(nets[k])==2
        return hits[0]
    a,b,c,d=pin(lead,'OUTPUT'),pin(lead,'INPUT'),pin(tail,'OUTPUT'),pin(tail,'INPUT')
    assert all(r['cell']==BUF for r in (a,b,c,d))
    assert b['inst']==c['inst'] and re.fullmatch(r'hold\d+',b['inst'])
    for name in [lead,tail]:
        old[name]=group[name];adjust(room,group[name],1)
    start=access(group[lead],a);end=access(group[tail],d)
    assert start and end,(lead,tail)
    route1=route(room,fn,start,end)
    assert route1 and length(route1)<length(group[lead])+length(group[tail])
    adjust(room,route1,-1);new[lead]=route1
    return dict(lane=lane,keep=lead,drop=tail,driver=a['inst'],cell=b['inst'],sink=d['inst'],
                old_nm=length(group[lead])+length(group[tail]),new_nm=length(route1))

def plan(work,bus,prior,libs,dest,fn):
    d=work/'inventory';prev=bus/'controls'
    for check in (d/'ok',prev/'power.ok',work/'reference/sta/FF.ok',work/'reference/sta/TT.ok'):require(check)
    grid=floorplan(d,prev)
    free=room_for_bus(bus,prior)
    room=free.copy()
    nets=pins(d);group=groups(d/'guides.tsv')
    assert nets.keys()==group.keys()
    old={};new={};cuts=[];taps=[];taken=set()
    for lane,lead,tail in [(2,'net41618','net41603'),(3,'net42000','net19334')]:
        cuts.append(setup(group,nets,lead,tail,lane,old,new,room,fn))
    request=json.loads((d/'endpoints.json').read_text())
    drivers={p['inst']:name for name,terms in nets.items() for p in terms if p['dir']=='OUTPUT'}
    by_source=defaultdict(list)
    for row in request['fast']:by_source[row['start']].append(row)
    for i,(start,targets) in enumerate(by_source.items()):
        best=min(row['slack_ps'] for row in targets)
        count=math.ceil((-best+14)/11)
        common=set.intersection(*(set(row['candidates']) for row in targets))
        options=[]
        for driver in targets[0]['candidates']:
            if driver not in common or driver not in drivers:continue
            net=drivers[driver]
            if net in old or len(nets[net])!=2:continue
            a,b=sorted(nets[net],key=lambda r:r['dir']!='OUTPUT')
            if (a['cell'],a['pin'],b['pin'])!=(BUF,'Y','A') or not re.fullmatch(r'BUFx[0-9]+f?_ASAP7_75t_R',b['cell']):continue
            entry=access(group[net],a);end=access(group[net],b)
            if entry and end:options.append((length(group[net]),net,a,b,entry,end))
        for dist,net,a,b,entry,end in sorted(options):
            if dist>16000:continue
            adjust(room,group[net],1)
            selected,segments=delay(room,fn,grid,taken,a,b,entry,end,count)
            if selected:
                old[net]=group[net]
                added=[]
                for j,(x,y,o) in enumerate(selected):
                    tag=f'fix{i:02d}_{j:02d}'
                    added.append(dict(name='late_'+tag,net='stage_'+tag,x=x,y=y,orient=o))
                names=[net]+[r['net'] for r in added]
                assert not new.keys()&set(names)
                new.update(zip(names,segments,strict=True))
                taps.append(dict(start=start,ends=[t['end'] for t in targets],min_ps=best,driver=a['inst'],
                                sink=b['inst'],lead=net,stages=added,old_nm=dist,new_nm=sum(map(length,segments))))
                print('DELAY',i,net,dist,len(selected),sum(map(length,segments)),flush=True)
                break
            adjust(room,group[net],-1)
        else:
            raise RuntimeError((i,start,'no access',[(z[0],z[1]) for z in options]))
    used=all_edges(old,free.shape)
    assert np.array_equal(room,free+used-all_edges(new,free.shape)) and room.min()>=0
    cost=all_measure(new,used,free)
    assert not any(x['new_overfull'] for x in cost.values())
    assert len(taps)==13 and sum(len(x['ends']) for x in taps)==14
    summary=dict(scope='Private GRT checkpoint relative to controls. Delay buffers are placement and timing candidates only.',
                  source=sha(prev/'short.odb'),models=model_lib(libs),cuts=cuts,delays=taps,cost=cost,
                  inserted=sum(len(x['stages']) for x in taps),removed=len(cuts),old_nets=len(old),new_nets=len(new))
    write_plan(dest,old,new,summary)
    with (dest/'changes.tsv').open('w') as f:
        for r in cuts:f.write('\t'.join(['CUT',r['keep'],r['driver'],r['sink'],r['cell'],r['drop']])+'\n')
        for r in taps:
            fields=[','.join(map(str,[s[k] for k in ('name','net','x','y','orient')])) for s in r['stages']]
            f.write('\t'.join(['ADD',r['lead'],r['driver'],r['sink']]+fields)+'\n')
    print('PLAN',summary['old_nets'],summary['new_nets'],summary['inserted'],cuts)

def run(fn):
    with tempfile.TemporaryDirectory() as temp:
        dll=Path(temp)/'search.so'
        subprocess.run(['g++','-O2','-std=c++17','-shared','-fPIC',str(Path(__file__).resolve().parents[1]/'search.cpp'),'-o',str(dll)],check=True)
        path=ct.CDLL(str(dll)).shorten
        path.argtypes=[ct.c_int,ct.c_int,ct.c_void_p,ct.c_int,ct.c_int,ct.c_int,ct.c_int,ct.c_void_p,ct.c_int]
        fn(*map(Path,sys.argv[1:]),path)
if __name__=='__main__':run(plan)
