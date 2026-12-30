"""Use higher layers on three data nets. Preserve the preceding clock tree exactly."""
from pathlib import Path
import sys,tempfile,ctypes as ct,subprocess
import numpy as np
from balance import (adjust,groups,length,all_edges,all_measure,count_vias,write_plan,require,sha)
from slew import budget,tree,taps

def build(work,bus,prior,q,fn):
    prev=work/'slew'
    for f in [prev/'short.ok',prev/'sta/TT.ok',prev/'sta/FF.ok',prev/'sta/SS.ok']:require(f)
    free=budget(bus,prior,work/'balanced')
    for tag,sign in [('original',1),('trial',-1)]:
        for rows in groups(prev/(tag+'.tsv')).values():adjust(free,rows,sign)
    src=groups(prev/'trial.tsv')
    old={k:src[k] for k in ['net41144','net41096','net41067']}
    used=all_edges(old,free.shape)
    room=free+used;new={};report=[]
    for k in old:
        space=room.copy();space[:4]=0
        after=tree(fn,space,old[k])
        assert after and sorted(taps(old[k]))==sorted(taps(after))
        new[k]=after;adjust(room,after,-1)
        report.append(dict(net=k,old_nm=length(old[k]),new_nm=length(after),old_vias=count_vias(old[k]),new_vias=count_vias(after)))
        print('UPPER',report[-1],flush=True)
    cost=all_measure(new,used,free)
    assert np.array_equal(room,free+used-all_edges(new,free.shape)) and room.min()>=0
    assert not any(c['new_overfull'] for c in cost.values())
    write_plan(q,old,new,dict(scope='Three signal guides moved to M6/M7. Original clock guides retained.',
               source=sha(prev/'short.odb'),report=report,cost=cost))

if __name__=='__main__':
    with tempfile.TemporaryDirectory() as d:
        dll=Path(d)/'route.so'
        subprocess.run(['g++','-DALL_LAYERS=1','-O2','-std=c++17','-shared','-fPIC',str(Path(__file__).resolve().parents[2]/'hold_path.cpp'),'-o',str(dll)],check=True)
        fn=ct.CDLL(str(dll)).grid_path
        fn.argtypes=[ct.c_int,ct.c_int,ct.c_void_p,ct.c_int,ct.c_int,ct.c_void_p,ct.c_void_p,ct.c_int]
        build(*map(Path,sys.argv[1:]),fn)
