"""Replan long physical detours on edge A, also considering slow-corner input slacks.

The search uses the same isolated routing grid. The final plan is always relative
to the unmodified netlist of the guide-only experiment. Preserve already measured
bypasses except where the TT common setup still fails.
"""
import csv,ctypes as ct,gzip,json,re,subprocess,sys,tempfile
from collections import Counter
from pathlib import Path
import numpy as np
from shortcut import (model_lib,terminal,from_tsv,topology,sha,timing,require,load_room,
                      read,raw,length,count_vias,adjust,all_edges,all_measure,check,
                      lower_guide,cell,PITCH,NX,NY,BUF)

def identity(libs,models):
    refs=model_lib(libs)
    for file in refs:
        with gzip.open(libs/file,'rt') as f:
            text=f.read()
        for model in models:
            assert re.fullmatch(r'BUFx\d+f?_ASAP7_75t_R',model)
            definition=text.split('  cell ('+model+') {')
            assert len(definition)==2
            body=definition[1].split('\n  cell (')[0]
            assert sorted(re.findall(r'^    pin \((\w+)\)',body,re.M))==['A','Y']
            assert not re.search(r'^\s+(?:ff|latch|three_state|statetable)\b',body,re.M)
            assert re.findall(r'^\s+function\s*:\s*"([^"]+)"',body,re.M)==['A']
            assert 'function : "A";' in body.split('pin (Y) {')[1].split('\n    pin (')[0]
    return refs

def options(seq,src,margin,need,deep):
    dist=[0]
    for row in seq[1:-1]:dist.append(dist[-1]+length(src[row['net']]))
    result=[]
    for l in range(1,len(seq)-2):
        entry=terminal(src[seq[l]['net']],seq[l],True)
        if not entry:continue
        for h in range(l+1,len(seq)-1):
            r=seq[h-1]
            if not re.fullmatch(r'(?:hold|wire)\d+',r['sink']):break
            if not deep and (r['model']!=BUF or not r['sink'].startswith('hold')):break
            end=terminal(src[seq[h]['net']],seq[h],False)
            if not end:continue
            direct=abs(entry[4]-end[4])+abs(entry[5]-end[5])
            if direct<1 or direct>(65000 if deep else 32000):continue
            old=dist[h]-dist[l-1]
            gain=(12 if deep else 16)*(h-l)+(.36 if deep else .65)*(old-direct)/1000
            if not 25<=gain<margin+35:continue
            # Prefer short replacement nets. Do not spend excess fast hold margin.
            score=min(gain,need)-.27*max(0,gain-need)-.00095*direct-.55*(h-l)
            result.append((-score,l,h,old,entry,end))
    return sorted(result)

def route(seq,src,room,func,margin,need,deep,released):
    path=np.zeros(8192,dtype=np.int32)
    for _,l,h,old,entry,end in options(seq,src,margin,need,deep)[:80 if deep else 30]:
        names=[r['net'] for r in seq[l:h+1]]
        if not released.issubset(names):continue
        a,b=[r[4]//PITCH+NX*(r[5]//PITCH) for r in (entry,end)]
        for name in set(names)-released:adjust(room,src[name],1)
        size=func(NX,NY,room.ctypes.data,a,b,1950 if deep else 980,60000,path.ctypes.data,len(path))
        if size>1:
            pts=list(map(cell,path[:size]))
            bends=[pts[0]]+[y for x,y,z in zip(pts,pts[1:],pts[2:]) if x[2]!=y[2] or y[2]!=z[2]]+[pts[-1]]
            trial=[entry,end]+[lower_guide(x,y) for x,y in zip(bends,bends[1:])]
            dist,via=check(trial,[(entry[4],entry[5],1),(end[4],end[5],1)])
            gain=(12 if deep else 16)*(h-l)+(.36 if deep else .65)*(old-dist)/1000
            if dist<old and dist<=(74000 if deep else 41000) and 25<=gain<margin:
                adjust(room,trial,-1)
                return trial,dict(from_stage=l,to_stage=h,keep_net=names[0],source=seq[l]['driver'],
                           sink=seq[h]['sink'],removed_buffers=[s['sink'] for s in seq[l:h]],
                           removed_nets=names[1:],old_nm=old,new_nm=dist,
                           old_vias=sum(count_vias(src[k]) for k in names),new_vias=via)
        for name in set(names)-released:adjust(room,src[name],-1)
    return None,None

def solve(bus,prior,libs,out,func):
    require(bus/'dump.ok')
    work=bus/'trim'
    case=bus/'cut'
    for p in (case,work):require(p/'short.ok')
    paths,links=topology(bus)
    tt,ff,ss=[timing(case/'sta',c,paths)[0] for c in ['TT','FF','SS']]
    ft=timing(work/'sta','FF',paths)[0]
    held=json.loads((case/'delta.json').read_text())['cuts']
    deep={i for i in paths if tt[i]['max']<-300 or ff[i]['max']<-300}
    keep={x['bit']:x for x in held if x['bit'] not in deep}
    grow={i for i in paths if ss[i]['max']<-300 and ft[i]['min']>200}-keep.keys()
    bits=sorted(grow|deep,key=lambda i:(ss[i]['max'],i))
    names={r['net'] for i in set(bits)|set(keep) for r in links[i][1:-1]}
    head,src=from_tsv(bus/'outputs.tsv',names)
    assert set(src)==names
    src.update(from_tsv(work/'trial.tsv',names)[1])
    free=load_room(prior)
    for name,sign in [('original',1),('trial',-1)]:
        for rows in read(work/(name+'.tsv'))[1].values():adjust(free,rows,sign)
    room=free.copy()
    cuts=list(keep.values())
    prev=read(case/'trial.tsv')[1]
    old={};new={}
    # Retained traces can already depend on capacity released by earlier fixes.
    # Every replacement must cover all the segments that were pre-released.
    released={}
    for x in held:
        base=x['keep_net']
        for name in [base]+x['removed_nets']:
            old[name]=src[name];adjust(room,src[name],1)
        if x['bit'] in deep:
            released[x['bit']]={base,*x['removed_nets']}
            continue
        new[base]=prev[base];adjust(room,new[base],-1)
    stats=Counter()
    for i in bits:
        # Both estimates are used only for ranking. Require STA later.
        margin=ft[i]['min']-(120 if i not in deep else 80)
        need=max(55,min(margin-5,(-ss[i]['max']-300)/1.24+65))
        if i in deep:need=margin-40
        trial,x=route(links[i],src,room,func,margin,need,i in deep,released.get(i,set()))
        if not x:
            stats['skipped']+=1
            if i in deep:print('UNRESOLVED',i,flush=True)
            continue
        x['bit']=i;cuts.append(x)
        for name in [x['keep_net']]+x['removed_nets']:old[name]=src[name]
        new[x['keep_net']]=trial
        stats['new']+=1
        if i in deep:print('REPLANNED',i,x['from_stage'],x['to_stage'],x['old_nm'],x['new_nm'],flush=True)
    assert deep<={x['bit'] for x in cuts}
    deleted={r['sink']:r['model'] for x in cuts for r in links[x['bit']][x['from_stage']:x['to_stage']]}
    models=identity(libs,set(deleted.values()))
    load=all_edges(old,free.shape)
    cost=all_measure(new,load,free)
    assert not any(x['new_overfull'] for x in cost.values())
    assert np.array_equal(room,free+load-all_edges(new,free.shape)) and room.min()>=0
    totals={k:sum(x[k] for x in cuts) for k in ['old_nm','new_nm','old_vias','new_vias']}
    assert len(old)==len(deleted)+len(new) and len(new)==len(cuts)
    plan=dict(scope='Additional SS search and non-inverting multi-drive-strength detours. Replayed from trim.',
              models=models,eligible=len(bits)+len(keep),affected=len(cuts),removed=len(deleted),retained=len(keep),
              search=dict(stats),identities=dict(Counter(deleted.values())),cost=cost,totals=totals,cuts=cuts)
    out.mkdir(exist_ok=True,parents=True)
    for name,table in [('original',old),('trial',new)]:
        with (out/(name+'.tsv')).open('w') as f:
            f.write(head);w=csv.writer(f,delimiter='\t',lineterminator='\n')
            for key,rows in sorted(table.items()):w.writerows((key,*raw(row)) for row in rows)
    with (out/'cuts.tsv').open('w') as f:
        for x in cuts:
            f.write('\t'.join([str(x['bit']),x['keep_net'],x['source'],x['sink'],','.join(x['removed_buffers']),','.join(x['removed_nets'])])+'\n')
    (out/'trace.log').write_text(''.join('TARGET '+n+'\n' for n in sorted(new)))
    (out/'delta.json').write_text(json.dumps(plan,indent=2)+'\n')
    (out/'models.tsv').write_text(''.join(n+'\t'+deleted[n]+'\n' for n in sorted(deleted)))
    print('REFINED',len(cuts),len(deleted),stats,totals,flush=True)

if __name__=='__main__':
    with tempfile.TemporaryDirectory() as t:
        so=Path(t)/'route.so'
        subprocess.run(['g++','-O2','-std=c++17','-shared','-fPIC',str(Path(__file__).with_name('search.cpp')),'-o',str(so)],check=True)
        fn=ct.CDLL(str(so)).shorten
        fn.argtypes=[ct.c_int,ct.c_int,ct.c_void_p,ct.c_int,ct.c_int,ct.c_int,ct.c_int,ct.c_void_p,ct.c_int]
        solve(*map(Path,sys.argv[1:]),fn)
