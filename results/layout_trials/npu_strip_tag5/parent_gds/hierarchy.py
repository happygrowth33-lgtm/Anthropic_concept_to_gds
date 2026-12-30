"""Extract the embedded strip and channel signals directly, preserving child output probes."""
from pathlib import Path
from collections import Counter,defaultdict
import json
import sys
import ctypes as c
import mdrc
from inputs import sha,lef,dimensions
from shapes import instances,ports
from extract import labels,expected,E,I


def flatten(root):
    types,ids=expected(root/'check/synth.json')
    ports={name:b for (cell,name),b in ids.items() if cell=='PIN'}
    strip_ids={(cell,name):b for (cell,name),b in ids.items() if cell!='PIN'}
    assert len(ports)==12032
    del ids
    chan=json.loads((root/'channel/channel.json').read_text())['modules']['npu_channel']
    assert {n:v['type'] for n,v in chan['cells'].items()}=={'u_strip':'npu_strip','u_flash':'npu_flash_end'}
    translate={}
    for p,bits in chan['cells']['u_strip']['connections'].items():
        for name,top_bit in labels(bits,p):
            assert top_bit not in translate
            translate[top_bit]=ports.pop(name)
    assert set(ports)=={'dl_v_o'}|{f'dl_d_o[{i}]' for i in range(2048)}
    def insert(key,b):
        assert key not in strip_ids
        strip_ids[key]=translate.get(b,-1-b)
    for p,d in chan['ports'].items():
        assert not d.get('offset') and not d.get('upto')
        for key,b in labels(d['bits'],p):insert(('PIN',key),b)
    for p,bits in chan['cells']['u_flash']['connections'].items():
        for name,b in labels(bits,p):insert(('u_flash',name),b)
    assert max(Counter(strip_ids.values()).values())==2
    assert len(translate)==9983 and len(strip_ids)==163517
    assert len(set(strip_ids.values()))==83351
    return types,strip_ids


def test(root):
    source=root/'build/npu_channel_with_strip.gds'
    digest=sha(source)
    assert digest==json.loads((root/'build/joined.json').read_text())['sha256']
    assert mdrc.open_gds(str(source))==.00025 and E.gds_top()==b'npu_channel_with_strip_trial'
    # Stop at M8. M8-M9 is verified separately by comparing every upper-layer
    # record and every M8 landing to the separately extracted channel.
    cuts=(I*4)(45,55,65,75)
    bad=(I*4)()
    metals=(I*5)(40,50,60,70,80)
    count=E.net_extract(metals,cuts,5,None,0,bad)
    print('EXTRACTED',count,list(bad),flush=True)
    types,ids=flatten(root)
    logical={}
    physical={}
    pg=defaultdict(set)
    probes=Counter()
    errors=Counter()
    examples=[]
    def probe(cell,pin,l,x,y):
        island=E.net_at(l-4,x,y)
        if island<0:errors['missing_metal']+=1
        side='flash' if cell=='u_flash' else 'strip'
        if pin in ('VDD','VSS'):
            pg[side,pin].add(island)
            probes['supply']+=1
            return
        probes['signal']+=1
        if pin=='x_req' and cell in ['tile[0].u_mac','tile[1].u_mac']:
            assert (cell,pin) not in ids
            n=(cell,pin)
            probes['extra']+=1
        else:n=ids.pop((cell,pin))
        if logical.setdefault(n,island)!=island:
            errors['open']+=1
            if len(examples)<5:examples.append(['open',cell,pin,n,island])
        if physical.setdefault(island,n)!=n:
            errors['short']+=1
            if len(examples)<5:examples.append(['short',cell,pin,n,island])
    q=(I*4)()
    for j in range(E.label_count(-1)):
        name=E.label(-1,j,q).decode().replace('\\','')
        level,dt,x,y=q
        assert dt==2
        if level==90:
            assert name in ('VDD','VSS')
            continue
        probe('PIN',name,level//10,x,y)
    assert probes['signal']==11828,probes
    for inst,k,x,y,orient in instances(root/'build/npu_strip.def'):
        path=root/'refs'/(k+'.lef')
        assert types.pop(inst)==k
        w,h=dimensions(path)
        for name,_,_,l,(a,b,u,v) in lef(path):
            probe(inst,name,int(l[1]),4*x+2*(a+u),4*y+(2*(b+v) if orient=='N' else 4*h-2*(b+v)))
    # The channel's top labels are on M9. Also sample all nested strip
    # M8 tracks, including the rails hidden by the hierarchy boundary.
    for pin,level,(a,b,u,v) in ports(root/'build/npu_strip.def'):
        if level=='M8' and u-a>40:
            assert a==0 and u==649728
            probe('strip_rail',pin,8,2*(a+u),2*(b+v))
    with (root/'channel/npu_flash_end.txt').open() as f:
        for line in f:
            if not line.startswith('PORT '):continue
            _,name,_,l,*coords=line.split()
            a,b,u,v=map(int,coords)
            probe('u_flash',name,int(l[1]),2*(a+u),6598848*4+2*(b+v))
    with (root/'channel/npu_flash_end.rails').open() as f:
        for line in f:
            pin,*coords=line.split()
            a,b,u,v=map(int,coords)
            probe('u_flash',pin,8,2*(a+u),6598848*4+2*(b+v))
    assert not types and not ids and probes['extra']==2, (len(ids),probes)
    assert probes['signal']==163519 and probes['supply']==5570,probes
    assert len(pg['strip','VDD'])==len(pg['strip','VSS'])==1
    assert len(pg['flash','VDD'])+len(pg['flash','VSS'])==623
    supply=set().union(*pg.values())
    assert len(supply)==625 and not supply.intersection(physical)
    pieces=set()
    for k in range(5):
        n=E.polygon_nets(k,None)
        buf=(I*(5*n))()
        assert E.polygon_nets(k,buf)==n
        pieces.update(buf[::5])
    unknown=pieces-set(physical)-supply
    result=dict(scope='M4 through M8. Independent M8-M9 check required. No leaf internals.',
                gds_sha256=digest,strip_netlist=sha(root/'check/synth.json'),channel_netlist=sha(root/'channel/channel.json'),
                logical_nets=len(logical)-2,paired=probes['signal']-len(logical),
                terminal_probes=probes['signal'],unused_output_probes=2,external_ports=11828,strip_port_joins=9983,
                M8_supply_probes=probes['supply'],separate_components_below_M9=len(supply),
                unsupported_cuts=list(bad),opens=errors['open'],shorts=errors['short'],
                missing_metal=errors['missing_metal'],isolated_islands=len(unknown),examples=examples)
    print('COMBINED_NETS',result['logical_nets'],probes,'errors',errors,'unassigned',len(unknown),examples[:2])
    (root/'check/combined_extracted.json').write_text(json.dumps(result,indent=2)+'\n')
    assert not errors and not unknown and not any(bad)


if __name__=='__main__':
    if not __debug__:raise RuntimeError('requires assertions')
    test(Path(sys.argv[1]))
