"""Group slow transition pins by actual driver and parasitic net, without double counting."""
from collections import Counter
from decimal import Decimal
from pathlib import Path
from models import sha
import csv
import json
import re
import sys

if not __debug__:
    raise RuntimeError('Use assertions')


def trace(file,log,model,out):
    records=json.loads(model.read_text())['corners']
    assert sha(log)==records['SS']['log_sha256']
    raw=log.read_text()
    pins={}
    for target,lim,slew in re.findall(r'^OVER slew (\S+)\s+([.\d]+)\s+([.\d]+)',raw,re.M):
        assert target not in pins
        pins[target]=(float(lim),float(slew))
    assert len(pins)==records['SS']['metrics']['slew_violations']
    assert len(pins)==2448
    info={}
    seen=set()
    names={}
    mode=None
    total=0
    for s in file.open():
        if s.startswith('*NAME_MAP'):
            mode='names'
        elif s.startswith('*PORTS'):
            mode='ports'
        elif s.startswith('*C_UNIT'):
            assert s.split()[1:] in (['1','PF'],['1.0','PF'],['1','pF'])
        elif s.startswith('*D_NET'):
            _,serial,cap=s.split()
            net=names[serial]
            cap=float(Decimal(cap)*1000)
            mode='net'
            total+=1
            terms={}
            sources=[]
        elif s.startswith('*CONN'):
            mode='terms'
        elif s.startswith('*CAP'):
            mode='other'
            failing=terms.keys() & pins.keys()
            if not failing:
                continue
            assert len(sources)==1,(net,sources)
            assert net not in info and not seen.intersection(failing)
            seen.update(failing)
            driver,cell=sources[0]
            worst=min(failing,key=lambda t:(-pins[t][1],t))
            label='other'
            if re.match(r'^l_d\[\d+\]$',net):
                label='l_d_output'
            elif any(t.startswith('u_rd.l_d[') for t in terms):
                label='l_d_register'
            elif any('/r_data[' in t for t in terms):
                label='r_data'
            elif any(t.startswith(('u_link/','u_adapter/','u_rd.lane[')) for t in terms):
                label='other_macro'
            info[net]=dict(group=label,cell=cell.replace('_ASAP7_75t_R',''),driver=driver,cap_fF=cap,
                           fanout=len(terms)-1,pins=len(failing),worst=worst,limit_ps=pins[worst][0],
                           slew_ps=pins[worst][1],failed_pins=' '.join(sorted(failing)))
        elif mode=='names' and s.strip():
            key,name=s.split()
            names[key]=name.replace('\\','')
        elif mode=='terms' and s.strip():
            cols=s.split()
            kind,key,direction=cols[:3]
            if kind=='*I':
                inst,p=key.split(':')
                pin=names[inst]+'/'+p.replace('\\','')
                if direction=='O':
                    sources.append((pin,cols[cols.index('*D')+1]))
            else:
                assert kind=='*P'
                pin=key.replace('\\','')
                if direction=='I':
                    sources.append((pin,'port'))
            assert pin not in terms
            terms[pin]=direction
    assert total==29402
    # These macro outputs have a transition arc and no external net in the DEF.
    idle=pins.keys()-seen
    assert idle=={'u_link/r_resp[0]', 'u_link/r_resp[1]'}
    netlist=file.with_suffix('.v').read_text()
    [link]=re.findall(r'^ npu_link_host u_link (.*?);',netlist,re.M|re.S)
    resp=[v.strip() for v in re.search(r'\.r_resp\(\{([^}]+)\}\)',link)[1].split(',')][::-1]
    assert len(resp)==12 and resp[:2]==['_NC16','_NC15']
    unloaded={}
    for bit in [0,1]:
        key='u_link/r_resp['+str(bit)+']'
        name=resp[bit]
        assert len(re.findall(r'\b'+name+r'\b',netlist))==2 and ' wire '+name+';' in netlist
        unloaded[key]=dict(alias=name,limit_ps=pins[key][0],slew_ps=pins[key][1])

    order=sorted(info,key=lambda n:(-info[n]['slew_ps'],n))
    counts=Counter()
    bins=Counter()
    for row in info.values():
        counts[row['group']]+=row['pins']
        bins[row['group']]+=1
    result=dict(corner='SS',pins=len(pins),routed_pins=len(seen),unloaded=unloaded,distinct_nets=len(order),pin_counts=counts,
                net_counts=bins,drivers=Counter(row['cell'] for row in info.values()),
                worst_net=order[0],worst=info[order[0]],spef_sha256=sha(file))
    print(result['distinct_nets'],counts,bins,result['drivers'].most_common(4))
    print(order[0],result['worst'])
    out.mkdir(parents=True,exist_ok=True)
    (out/'slew.json').write_text(json.dumps(result,indent=2)+'\n')
    with (out/'slew.csv').open('w',newline='') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow(['net',*info[order[0]].keys()])
        for n in order:
            w.writerow([n,*info[n].values()])


if __name__=='__main__':
    trace(*map(Path,sys.argv[1:]))
