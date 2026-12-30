"""Trade back a little setup slack on inputs with low fast hold margin.

Use the first feasible shorter cut. Keep the same terminal guides, and restore
all guide segments outside the new cut exactly as in the guide-only reference.
"""
import csv,ctypes as ct,json,subprocess,sys,tempfile
from pathlib import Path
from collections import Counter
import numpy as np
from refine import (identity,terminal,topology,timing,require,load_room,raw,length,
                    count_vias,adjust,all_edges,all_measure,check,lower_guide,cell,PITCH,NX,NY)
from verify import groups

def choose(seq,x,old,room,func):
    orig=x['from_stage'],x['to_stage']
    first,last=orig
    path=np.zeros(8192,dtype=np.int32)
    options=[]
    for l in range(first,last):
        for h in range(l+1,last+1):
            if (l,h)==orig:continue
            kept=sum(length(old[seq[k]['net']]) for k in range(first,last+1) if k<l or k>h)
            # Prefer an estimated 100-180 ps of recovered minimum delay.
            recovery=.46*kept/1000+12*((l-first)+(last-h))
            if recovery<65 or recovery>250:continue
            options.append((abs(recovery-140),l,h))
    for _,l,h in sorted(options):
        retained={seq[k]['net']:old[seq[k]['net']] for k in range(first,last+1) if k<l or k>h}
        diff=all_edges(retained,room.shape)
        if np.any(diff>room):continue
        avail=room-diff
        names=[v['net'] for v in seq[l:h+1]]
        entry=terminal(old[names[0]],seq[l],True)
        end=terminal(old[names[-1]],seq[h],False)
        if not entry or not end:continue
        a,b=[r[4]//PITCH+NX*(r[5]//PITCH) for r in (entry,end)]
        size=func(NX,NY,avail.ctypes.data,a,b,1650,65000,path.ctypes.data,len(path))
        if size<=1:continue
        pts=list(map(cell,path[:size]))
        bends=[pts[0]]+[y for x,y,z in zip(pts,pts[1:],pts[2:]) if x[2]!=y[2] or y[2]!=z[2]]+[pts[-1]]
        trial=[entry,end]+[lower_guide(x,y) for x,y in zip(bends,bends[1:])]
        dist,via=check(trial,[(entry[4],entry[5],1),(end[4],end[5],1)])
        if dist>55000:continue
        adjust(avail,trial,-1)
        room[:]=avail
        return trial,dict(bit=x['bit'],from_stage=l,to_stage=h,keep_net=names[0],source=seq[l]['driver'],
              sink=seq[h]['sink'],removed_buffers=[s['sink'] for s in seq[l:h]],removed_nets=names[1:],
              old_nm=sum(length(old[k]) for k in names),new_nm=dist,
              old_vias=sum(count_vias(old[k]) for k in names),new_vias=via)
    raise ValueError(f"No legal replacement for {x['bit']}")

def solve(bus,prior,libs,out,func):
    case=bus/'round2'
    require(case/'short.ok')
    paths,links=topology(bus)
    ff=timing(case/'sta','FF',paths)[0]
    initial=json.loads((case/'delta.json').read_text())
    old=groups(case/'original.tsv')
    new=groups(case/'trial.tsv')
    free=load_room(prior)
    for name,sign in [('original',1),('trial',-1)]:
        for rows in groups(bus/'trim'/(name+'.tsv')).values():adjust(free,rows,sign)
    room=free+all_edges(old,free.shape)-all_edges(new,free.shape)
    assert room.min()>=0
    cuts=[];revisited=[]
    for x in initial['cuts']:
        i=x['bit']
        if ff[i]['min']<90 and ff[i]['max']>100:
            adjust(room,new.pop(x['keep_net']),1)
            trial,x=choose(links[i],x,old,room,func)
            new[x['keep_net']]=trial
            revisited.append(i)
            print('RESTORED',i,x['from_stage'],x['to_stage'],x['old_nm'],x['new_nm'],flush=True)
        cuts.append(x)
    assert revisited
    old={n:old[n] for x in cuts for n in [x['keep_net']]+x['removed_nets']}
    deleted={r['sink']:r['model'] for x in cuts for r in links[x['bit']][x['from_stage']:x['to_stage']]}
    models=identity(libs,set(deleted.values()))
    load=all_edges(old,free.shape)
    cost=all_measure(new,load,free)
    assert not any(x['new_overfull'] for x in cost.values())
    assert np.array_equal(room,free+load-all_edges(new,free.shape)) and room.min()>=0
    totals={k:sum(x[k] for x in cuts) for k in ['old_nm','new_nm','old_vias','new_vias']}
    assert len(old)==len(deleted)+len(new) and len(new)==len(cuts)
    plan=dict(scope='Fast hold margin experiment starting from round2. Replayed from trim.',
              models=models,eligible=initial['eligible'],affected=len(cuts),removed=len(deleted),revisited=revisited,
              identities=dict(Counter(deleted.values())),cost=cost,totals=totals,cuts=cuts)
    out.mkdir(exist_ok=True,parents=True)
    assert not (out/'inputs.sha256').exists()
    for name,table in [('original',old),('trial',new)]:
        with (out/(name+'.tsv')).open('w') as f:
            f.write((case/'trial.tsv').read_text().splitlines()[0]+'\n')
            w=csv.writer(f,delimiter='\t',lineterminator='\n')
            for key,rows in sorted(table.items()):w.writerows((key,*raw(row)) for row in rows)
    with (out/'cuts.tsv').open('w') as f:
        for x in cuts:
            f.write('\t'.join([str(x['bit']),x['keep_net'],x['source'],x['sink'],','.join(x['removed_buffers']),','.join(x['removed_nets'])])+'\n')
    (out/'trace.log').write_text(''.join('TARGET '+n+'\n' for n in sorted(new)))
    (out/'delta.json').write_text(json.dumps(plan,indent=2)+'\n')
    (out/'models.tsv').write_text(''.join(n+'\t'+deleted[n]+'\n' for n in sorted(deleted)))
    print('RETAINED',len(cuts),len(deleted),totals,flush=True)

if __name__=='__main__':
    with tempfile.TemporaryDirectory() as t:
        so=Path(t)/'route.so'
        subprocess.run(['g++','-O2','-std=c++17','-shared','-fPIC',str(Path(__file__).with_name('search.cpp')),'-o',str(so)],check=True)
        fn=ct.CDLL(str(so)).shorten
        fn.argtypes=[ct.c_int,ct.c_int,ct.c_void_p,ct.c_int,ct.c_int,ct.c_int,ct.c_int,ct.c_void_p,ct.c_int]
        solve(*map(Path,sys.argv[1:]),fn)
