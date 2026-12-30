"""Screen inverter substitutions without changing the floorplan or the measured database."""
import sys,json,re
from collections import defaultdict,Counter
from pathlib import Path
from review import base,measure,root

def inv(library):
    out={}
    for g in re.finditer(r'^MACRO (INV(?:x1|xp33|xp67)_ASAP7_75t_R)\s*(.*?)^END \1\b',library.read_text(),re.M|re.S):
        name,body=g.groups()
        assert 'SIZE 0.162 BY 0.27 ;' in body
        rect=lambda s:[tuple(round(float(x)*1000) for x in a) for a in re.findall(r'RECT ([\d.-]+) ([\d.-]+) ([\d.-]+) ([\d.-]+) ;',s)]
        out[name]={k:rect(s) for k,s in re.findall(r'^  PIN (A|Y|VDD|VSS)\n(.*?)^  END \1',body,re.M|re.S)}
    assert len(out)==3
    for k in ['VDD','VSS','Y']:
        assert len({str(ports[k]) for ports in out.values()})==1
    return out

def make(t,l,out):
    for f in ['route.ok','check.ok','extract.ok','sta/FF.ok']:measure.verify(t/f)
    assert measure.sha(l)==json.loads((root/'measured/hold_taps/plan.json').read_text())['lef_sha256']
    masters=inv(l)
    nominal='INVx1_ASAP7_75t_R'
    tiny='INVxp33_ASAP7_75t_R'
    targets={z:float(w) for w,s,z in re.findall(r'^NEG min ([-.\d]+) (\S+) (u_adapter/r_pl_cfg\[\d+\])$',(t/'sta/FF.log').read_text(),re.M)}
    assert len(targets)==8
    q=base(t)
    path=q/'6_final.def'
    locations={}
    contact={}
    nets={}
    candidates={}
    with path.open() as f:
        for line in f:
            if line.startswith('COMPONENTS '):break
        for line in f:
            if line.startswith('END COMPONENTS'):break
            if ' '+nominal+' ' in line:
                key=line.split()[1].replace('\\','')
                x,y,ori=line.split(' + PLACED ( ')[1].replace(')','').split()[:3]
                locations[key]=(int(x),int(y),ori)
        for line in f:
            if line.startswith('NETS '):break
        for line in f:
            if line.startswith('END NETS'):break
            if not line.startswith('    - '):continue
            key=line.split()[1]
            pins={a+'/'+b for a,b in re.findall(r'\( (\S+) (\S+) \)',line.replace('\\',''))}
            hits=pins&targets.keys()
            if hits:
                end,=hits
                driver,=pins-hits
                assert driver.endswith('/Y') and driver[:-2] in locations
                candidates[end]=driver[:-2]
            match=[p for p in pins if p.endswith(('/Y','/A')) and p[:-2] in locations]
            if not match:continue
            coords=[]
            for term in match:contact[term]=key
            for line in f:
                if ' VIA12' in line:coords.append(tuple(map(int,re.search(r'\( (\d+) (\d+) \) VIA12',line).groups())))
                if ';' in line:break
            nets[key]=coords
    assert candidates.keys()==targets.keys()
    actual=measure.read_spef(q/'6_final.spef',{contact[v+'/'+p] for v in candidates.values() for p in ['A','Y']},'npu_flash_end')
    rows=[]
    for end,inst in candidates.items():
        x,y,ori=locations[inst]
        assert ori in ('N','FS')
        obs={}
        for pin in ('A','Y'):
            name=inst+'/'+pin
            label=contact[name]
            props=actual[label]
            if pin=='Y':assert props['driver']==name and props['loads']=={end}
            else:assert name in props['loads']
            obs[pin]=[]
            for a,b in nets[label]:
                u,v=a-x,b-y if ori=='N' else y+270-b
                if not (0<u<162 and 0<v<270):continue
                assert any(h<=u<=j and k<=v<=w for h,k,j,w in masters[nominal][pin])
                fits=all(any(h<=u<=j and k<=v<=w for h,k,j,w in m[pin]) for m in masters.values())
                obs[pin].append([u,v,fits])
            assert obs[pin]
        legal=all(s[2] for a in obs.values() for s in a)
        rows.append(dict(inst=inst,target=end,ff_ps=targets[end],x=x,y=y,ori=ori,access=obs,centres_retained=legal,
                     output_fF=actual[contact[inst+'/Y']]['wire_fF']))
    out.mkdir(exist_ok=True)
    for strength in ['xp33','xp67']:
        (out/(strength+'.txt')).write_text(''.join(f"{r['inst']} {nominal} INV{strength}_ASAP7_75t_R {r['x']} {r['y']}\n" for r in rows if r['centres_retained']))
    (out/'plan.json').write_text(json.dumps(dict(scope='Via-centre check only. Further DRC and re-extraction required.',def_sha256=measure.sha(path),rows=rows),indent=2)+'\n')
    print('CONTROL_PINS',len(rows),sum(r['centres_retained'] for r in rows),[(r['inst'],r['access']['A']) for r in rows])
if __name__=='__main__':make(*map(Path,sys.argv[1:]))
