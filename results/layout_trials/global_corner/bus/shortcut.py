"""Plan a single shorter chain per setup-limited SRAM input on an edge A copy.

Only unbranched hold cells with a non-inverting BUFx2 model may be removed.
Keep both endpoint cells, including the boundary driver and the SRAM driver.
Each trial must be measured again in OpenSTA after the database is reopened.
"""
from pathlib import Path
from collections import defaultdict,Counter
import csv,ctypes as ct,gzip,json,re,subprocess,sys,tempfile
import numpy as np
from plan import (topology,timing,require,load_room,read,norm,raw,length,count_vias,
                  adjust,all_edges,all_measure,check,lower_guide,cell,PITCH,NX,NY)
from inputs import sha

BUF='BUFx2_ASAP7_75t_R'
def model_lib(folder):
    models={}
    for corner in ('TT','FF','SS'):
        libs=list(folder.glob('*_INVBUF_RVT_'+corner+'_*.lib.gz'))
        assert len(libs)==1
        with gzip.open(libs[0],'rt') as f:
            text=f.read().split('  cell ('+BUF+') {')[1].split('\n  cell (')[0]
        assert sorted(re.findall(r'^    pin \((\w+)\)',text,re.M))==['A','Y']
        assert re.findall(r'^\s+function\s*:\s*"([^"]+)"',text,re.M)==['A']
        assert 'function : "A";' in text.split('pin (Y) {')[1].split('\n    pin (')[0]
        models[libs[0].name]=sha(libs[0])
    return models

def terminal(rows,r,output):
    x,y=(int(r['out_x']),int(r['out_y'])) if output else (int(r['in_x']),int(r['in_y']))
    result=[]
    for v in rows:
        a,b,t,c,x1,y1,x2,y2=raw(v)
        if t and not c and a=='M1' and b=='M2' and x1<=x<x2 and y1<=y<y2:result.append(v)
    return result[0] if len(result)==1 else None

def from_tsv(table,names):
    result=defaultdict(list)
    with table.open() as f:
        head=next(f)
        for row in f:
            name,a,b,*xy=row.split('\t')
            if name in names:result[name].append(norm((a,b,*map(int,xy))))
    return head,result

def order(seq,src,minimum,maximum):
    distance=[0]
    for r in seq[1:-1]:
        distance.append(distance[-1]+length(src[r['net']]))
    options=[]
    for l in range(1,len(seq)-2):
        entry=terminal(src[seq[l]['net']],seq[l],True)
        if not entry:continue
        for h in range(l+1,min(len(seq)-1,l+14)):
            if seq[h-1]['model']!=BUF or not re.fullmatch(r'hold\d+',seq[h-1]['sink']):break
            end=terminal(src[seq[h]['net']],seq[h],False)
            if end is None:continue
            direct=abs(entry[4]-end[4])+abs(entry[5]-end[5])
            if direct==0 or direct>43000:continue
            prior=distance[h]-distance[l-1]
            # Rank prospects only. Replayed min and max timing determine viability.
            gain=16*(h-l)+0.65*(prior-direct)/1000
            goal=min(maximum,minimum+350)
            if gain>maximum+50 or gain<35:continue
            rank=(min(goal,gain)-0.3*max(0,gain-goal)-0.0008*direct-1.5*(h-l))
            options.append((-rank,l,h,prior,entry,end))
    return sorted(options)

def solve(d,prior,libs,out,func):
    models=model_lib(libs)
    require(d/'dump.ok')
    checkdir=d/'trim'
    require(checkdir/'short.ok')
    paths,links=topology(d)
    sta=[timing(checkdir/'sta',c,paths) for c in ['TT','FF']]
    tt,ff=[s[0] for s in sta]
    assert sta[0][2]['guided_odb']==sta[1][2]['guided_odb']==sha(checkdir/'short.odb')
    bits=sorted([i for i in paths if min(tt[i]['max'],ff[i]['max'])<-300 and min(tt[i]['min'],ff[i]['min'])>200],key=lambda i:(tt[i]['max'],i))
    names=set(r['net'] for i in bits for r in links[i][1:-1])
    head,src=from_tsv(d/'outputs.tsv',names)
    assert set(src)==names
    free=load_room(prior)
    for name,sign in [('original',1),('trial',-1)]:
        for rows in read(checkdir/(name+'.tsv'))[1].values():adjust(free,rows,sign)
    src.update(from_tsv(checkdir/'trial.tsv',names)[1])
    room=free.copy()
    cuts=[];old={};new={}
    path=np.zeros(8192,dtype=np.int32)
    stats=Counter()
    for i in bits:
        seq=links[i]
        # Protect at least 100 ps in both previously measured corners during ranking.
        # This heuristic is followed by a fresh, full per-path STA run.
        maximum=min(ff[i]['min']-100,tt[i]['min']-100)
        minimum=max(0,-tt[i]['max']-300)
        options=order(seq,src,minimum,maximum)
        for score,l,h,prior_nm,entry,end in options[:30]:
            stations=seq[l:h+1]
            names=[r['net'] for r in stations]
            a,b=[r[4]//PITCH+NX*(r[5]//PITCH) for r in (entry,end)]
            assert a!=b
            for k in names:adjust(room,src[k],1)
            size=func(NX,NY,room.ctypes.data,a,b,1250,30000,path.ctypes.data,len(path))
            stats['tested']+=1
            if size>1:
                pts=list(map(cell,path[:size]))
                bends=[pts[0]]+[y for x,y,z in zip(pts,pts[1:],pts[2:]) if x[2]!=y[2] or y[2]!=z[2]]+[pts[-1]]
                trial=[entry,end]+[lower_guide(x,y) for x,y in zip(bends,bends[1:])]
                dist,via=check(trial,[(entry[4],entry[5],1),(end[4],end[5],1)])
                relief=16*(h-l)+.65*(prior_nm-dist)/1000
                if dist<=60000 and dist<prior_nm and relief>=35 and relief<maximum:
                    assert not set(old)&set(names)
                    for k in names:old[k]=src[k]
                    new[names[0]]=trial
                    adjust(room,trial,-1)
                    cuts.append(dict(bit=i,from_stage=l,to_stage=h,keep_net=names[0],source=seq[l]['driver'],
                                sink=seq[h]['sink'],removed_buffers=[s['sink'] for s in stations[:-1]],
                                removed_nets=names[1:],old_nm=prior_nm,new_nm=dist,
                                old_vias=sum(count_vias(src[k]) for k in names),new_vias=via))
                    break
            for k in names:adjust(room,src[k],-1)
        else: stats['skipped']+=1
    load=all_edges(old,free.shape)
    cost=all_measure(new,load,free)
    assert cuts and not any(x['new_overfull'] for x in cost.values())
    assert np.array_equal(room,free+load-all_edges(new,free.shape)) and room.min()>=0
    totals={k:sum(x[k] for x in cuts) for k in ['old_nm','new_nm','old_vias','new_vias']}
    changes=sum(len(x['removed_buffers']) for x in cuts)
    assert len(old)==changes+len(new) and len(new)==len(cuts)
    info=dict(scope='Single-sink non-inverting hold buffer chains. Endpoint access guides preserved. Capacity estimates only.',
              models=models,eligible=len(bits),affected=len(cuts),removed=changes,cost=cost,totals=totals,search=dict(stats),cuts=cuts)
    out.mkdir(exist_ok=True,parents=True)
    for name,table in [('original',old),('trial',new)]:
        with (out/(name+'.tsv')).open('w') as f:
            f.write(head);w=csv.writer(f,delimiter='\t',lineterminator='\n')
            for key,rows in sorted(table.items()):w.writerows((key,*raw(row)) for row in rows)
    with (out/'cuts.tsv').open('w') as f:
        for item in cuts:
            f.write('\t'.join([str(item['bit']),item['keep_net'],item['source'],item['sink'],','.join(item['removed_buffers']),','.join(item['removed_nets'])])+'\n')
    (out/'trace.log').write_text(''.join('TARGET '+n+'\n' for n in sorted(new)))
    (out/'delta.json').write_text(json.dumps(info,indent=2)+'\n')
    print('BUS_CUTS',len(bits),len(new),changes,totals,stats,flush=True)

if __name__=='__main__':
    with tempfile.TemporaryDirectory() as t:
        so=Path(t)/'route.so'
        subprocess.run(['g++','-O2','-std=c++17','-shared','-fPIC',str(Path(__file__).with_name('search.cpp')),'-o',str(so)],check=True)
        fn=ct.CDLL(str(so)).shorten
        fn.argtypes=[ct.c_int,ct.c_int,ct.c_void_p,ct.c_int,ct.c_int,ct.c_int,ct.c_int,ct.c_void_p,ct.c_int]
        solve(*map(Path,sys.argv[1:]),fn)
