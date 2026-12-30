"""Replay the exact SRAM-edge experiment with a separate, resized database."""
import json,sys,hashlib
from pathlib import Path
from unittest.mock import patch
here=Path(__file__).resolve().parent
sys.path[:0]=[str(here.parents[1]),str(here.parent/'corners')]
from measure import probe
from screen import timing,sep
if not __debug__:raise ValueError('Enable assertions')
def read(f):return json.loads(f.read_text())
def run(rt,home,base,ref,dest,corner):
    assert corner in ['FF','SS','TT']
    before=read(here.parent/'measured/checked.json')
    physical=read(base/'checked.json')
    assert physical['parent_odb_sha256']==before['trial_odb_sha256']
    db=base/'drive.odb'
    assert physical['trial_odb_sha256']==probe.sha(db)
    m=read(ref/(corner+'.json'))
    tcl=(ref/'check.tcl').read_text()
    assert probe.sha(ref/'check.tcl')==m['inputs']['check.tcl']
    assert m['inputs']['guided_odb']==physical['parent_odb_sha256']
    assert tcl.count('estimate_parasitics -global_routing')==1
    with patch.object(probe,'tcl',return_value=tcl):
        probe.run(rt,home,m['run'],corner,dest,guided=db)
    now=read(dest/(corner+'.json'))
    m['inputs']['guided_odb']=physical['trial_odb_sha256']
    assert now==m
    print('DRIVER_CHECKED',corner)
def report(ref,base,corner):
    b=base/corner
    m=read(ref/(corner+'.json'))['inputs']
    dig={'baseline_odb_sha256':m['5_1_grt.odb'],'saved':{'original_guide_sha256':m['route.guide']},'trial_odb_sha256':m['guided_odb']}
    a,x,left,w1,s1=timing.read(corner,ref,True,dig)
    dig['trial_odb_sha256']=read(base/'checked.json')['trial_odb_sha256']
    d,y,right,w2,s2=timing.read(corner,b,True,dig)
    assert a==d and w1==w2 and not any('EST-0026' in ln for ln in w2)
    assert (ref/'check.tcl').read_bytes()==(b/'check.tcl').read_bytes()
    for f in (ref,b):
        raw=(f/'probe.log').read_text()
        assert 'CROSS_COMPLETE '+corner in raw
        assert ('DRIVER_CHECKED ' if f==b else 'CROSS_INPUT_OK ')+corner in raw
    old=sep((ref/'probe.log').read_text(),corner)
    new=sep((b/'probe.log').read_text(),corner)
    assert old.keys()==new.keys()
    result=dict(corner=corner,before=x,after=y,old_sha256=s1,new_sha256=s2,changed={},pins={},limits={})
    for family,sense in old:
        e=old[family,sense]
        r=new[family,sense]
        label=family+'_'+sense
        assert r.keys()==e.keys()
        result['changed'][label]=[]
        result['limits'][label]=dict(measured=len(e),worst=min(v[0] for v in r.values()),failed=sum(v[0]<0 for v in r.values()))
        for pin,(slack,src) in e.items():
            assert r[pin][1]==src
            if slack!=r[pin][0]:result['changed'][label].append(pin)
            if pin in ('u_wr.bank[1].u_data.m.col[3].u_ram/raddr[1]','u_wr.bank[1].u_data.m.col[3].u_ram/raddr[3]'):
                result['pins'].setdefault(pin,{})[sense]=dict(before=slack,after=r[pin][0],change=round(r[pin][0]-slack,6))
    assert len(result['pins'])==2
    (b/'result.json').write_text(json.dumps(result,indent=2)+'\n')
    print(corner,'setup',y['common_setup_ps'],'hold',y['hold_ps'],'slew',y['slew_violations'],'address',result['limits']['BUS_max'])
    for pin,row in result['pins'].items():print(pin,row['max'],row['min']['after'])
if __name__=='__main__':
    if sys.argv[1]=='run':run(*map(Path,sys.argv[2:7]),sys.argv[7])
    elif sys.argv[1]=='report':report(*map(Path,sys.argv[2:4]),sys.argv[4])
    else:raise ValueError()

