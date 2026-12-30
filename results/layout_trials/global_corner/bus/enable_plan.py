"""Shorten the unbranched parts of the two setup-limiting f_v trees."""
from pathlib import Path
from collections import Counter
import csv,ctypes as ct,json,re,subprocess,sys,tempfile
import numpy as np
from valid_report import paths,read_tree
from verify import groups
from shortcut import (BUF,model_lib,require,terminal,raw,load_room,adjust,all_edges,all_measure,
                      check,lower_guide,cell,length,count_vias,PITCH,NX,NY)

def make(bus,prior,lib,out,func):
    d=bus/'valid'
    require(d/'dump.ok')
    require(bus/'hold/short.ok')
    read_tree(bus)
    ff=paths(bus,'FF')
    tt=paths(bus,'TT')
    ss=paths(bus,'SS')
    assert ff.keys()==tt.keys()==ss.keys()
    with (d/'pins.tsv').open() as f:
        pins={r['net']:r for r in csv.DictReader(f,delimiter='\t')}
    with (d/'hold.tsv').open() as f:
        tree=list(csv.DictReader(f,delimiter='\t'))
    refs=groups(d/'guides.tsv')
    free=load_room(prior)
    for step in ('trim','hold'):
        for stem,sign in [('original',1),('trial',-1)]:
            for rows in groups(bus/step/(stem+'.tsv')).values():adjust(free,rows,sign)
    room=free.copy()
    old={};new={};cuts=[]
    for lane,l,h in [(2,2,8),(3,1,5)]:
        limit=min(val['min'] for (i,_),val in ff.items() if i==lane)
        assert limit>300 and min(val['max'] for (i,_),val in tt.items() if i==lane)<-300
        branch=min(int(r['depth']) for r in tree if int(r['lane'])==lane and int(r['loads'])>1)
        assert h<branch
        nets=[r['net'] for r in tree if int(r['lane'])==lane and l<=int(r['depth'])<=h]
        assert len(nets)==h-l+1
        seq=[pins[k] for k in nets]
        assert all(r['model']==BUF and re.fullmatch(r'hold\d+',r['sink']) for r in seq)
        assert all(a['sink']==b['driver'] for a,b in zip(seq,seq[1:]))
        start=terminal(refs[nets[0]],seq[0],True)
        end=terminal(refs[nets[-1]],seq[-1],False)
        if end is None and seq[-1]['sink']=='hold41793':
            # This MX pin has a finger below the GCell edge at y=130530.
            # Its placement origin is (153198,130410) and its master height is 270.
            # The original M1 guide covers that finger, even though the pin
            # average is 15 nm above the edge. Preserve the original access box.
            log=(d/'box.log').read_text()
            assert 'PIN_BOX 153216 130473 153271 130617' in log and 'PIN_DONE' in log
            assert 'PIN_LAYER M1 18 189 55 207' in log
            assert 'hold41793\tBUFx2_ASAP7_75t_R\tMX\t153198\t130410\t' in (bus/'hold/after-cells.tsv').read_text()
            finger=dict(seq[-1],in_x=153198+36,in_y=130410+270-198)
            end=terminal(refs[nets[-1]],finger,False)
        assert start and end
        for name in nets:
            old[name]=refs[name]
            adjust(room,old[name],1)
        a,b=[r[4]//PITCH+NX*(r[5]//PITCH) for r in (start,end)]
        path=np.zeros(8192,dtype=np.int32)
        n=func(NX,NY,room.ctypes.data,a,b,900,25000,path.ctypes.data,len(path))
        assert n>1,(lane,n)
        pts=list(map(cell,path[:n]))
        bends=[pts[0]]+[y for x,y,z in zip(pts,pts[1:],pts[2:]) if x[2]!=y[2] or y[2]!=z[2]]+[pts[-1]]
        plan=[start,end]+[lower_guide(x,y) for x,y in zip(bends,bends[1:])]
        dist,via=check(plan,[(r[4],r[5],1) for r in (start,end)])
        assert 0<dist<24000
        adjust(room,plan,-1)
        new[nets[0]]=plan
        cuts.append(dict(lane=lane,from_stage=l,to_stage=h,first_branch=branch,keep_net=nets[0],
                      source=seq[0]['driver'],sink=seq[-1]['sink'],removed_buffers=[r['sink'] for r in seq[:-1]],
                      removed_nets=nets[1:],old_nm=sum(length(refs[k]) for k in nets),new_nm=dist,
                      old_vias=sum(count_vias(refs[k]) for k in nets),new_vias=via,original_fast_hold_ps=limit))
    used=all_edges(old,free.shape)
    assert np.array_equal(room,free+used-all_edges(new,free.shape)) and room.min()>=0
    cost=all_measure(new,used,free)
    assert not any(x['new_overfull'] for x in cost.values())
    out.mkdir(exist_ok=True,parents=True)
    assert not (out/'short.odb').exists()
    header=(d/'guides.tsv').read_text().splitlines()[0]
    for name,table in [('original',old),('trial',new)]:
        with (out/(name+'.tsv')).open('w') as f:
            f.write(header+'\n');w=csv.writer(f,delimiter='\t',lineterminator='\n')
            for k,rows in sorted(table.items()):w.writerows((k,*raw(r)) for r in rows)
    with (out/'cuts.tsv').open('w') as f:
        for x in cuts:
            f.write('\t'.join([str(x['lane']),x['keep_net'],x['source'],x['sink'],','.join(x['removed_buffers']),','.join(x['removed_nets'])])+'\n')
    (out/'trace.log').write_text(''.join('TARGET '+n+'\n' for n in sorted(new)))
    info=dict(scope='Two single-load runs before the first f_v branch. No branching cell is removed.',
              models=model_lib(lib),cost=cost,cuts=cuts)
    (out/'delta.json').write_text(json.dumps(info,indent=2)+'\n')
    print('ENABLE_PLAN',[(x['lane'],x['old_nm'],x['new_nm'],len(x['removed_buffers'])) for x in cuts])

if __name__=='__main__':
    with tempfile.TemporaryDirectory() as t:
        so=Path(t)/'route.so'
        subprocess.run(['g++','-O2','-std=c++17','-shared','-fPIC',str(Path(__file__).with_name('search.cpp')),'-o',str(so)],check=True)
        fn=ct.CDLL(str(so)).shorten
        fn.argtypes=[ct.c_int,ct.c_int,ct.c_void_p,ct.c_int,ct.c_int,ct.c_int,ct.c_int,ct.c_void_p,ct.c_int]
        make(*map(Path,sys.argv[1:]),fn)
