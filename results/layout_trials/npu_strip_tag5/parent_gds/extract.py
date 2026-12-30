"""Extract and compare actual M4-M8 electrical islands in the GDS against Yosys bit IDs."""
from collections import Counter,defaultdict
import ctypes as c
import json
import sys
from pathlib import Path
from inputs import lef,sha,dimensions
from shapes import instances
import mdrc

E=mdrc.E
I=c.c_int32


def labels(bits,key):
    assert all(type(bit)==int for bit in bits)
    for i,bit in enumerate(bits):
        yield key if len(bits)==1 else f'{key}[{i}]',bit


def expected(model):
    design=json.loads(model.read_text())['modules']['npu_strip']
    types={k:v['type'] for k,v in design['cells'].items()}
    assert len(types)==15
    ids={}
    for owner,cell in design['cells'].items():
        for pin,bits in cell['connections'].items():
            for key,b in labels(bits,pin):ids[owner,key]=b
    for pin,port in design['ports'].items():
        assert not port.get('offset') and not port.get('upto')
        for key,b in labels(port['bits'],pin):ids['PIN',key]=b
    assert len(ids)==157128 and Counter(Counter(ids.values()).values())=={1:848,2:78140}
    return types,ids


def extract(root,stem):
    target=root/'build'/(stem+'.gds')
    info=json.loads(target.with_suffix('.json').read_text())
    digest=sha(target)
    assert digest==info['sha256']
    assert mdrc.open_gds(str(target))==.00025 and E.gds_top()==b'npu_strip_parent_trial'
    metal=(I*5)(40,50,60,70,80)
    cuts=(I*4)(45,55,65,75)
    bad=(I*4)()
    count=E.net_extract(metal,cuts,5,None,0,bad)
    print('POLYGONS',count,'UNSUPPORTED',list(bad),flush=True)
    types,ids=expected(root/'check/synth.json')
    endpoints=defaultdict(list)
    power=defaultdict(list)
    unbound=[]
    missing=[]
    external=0
    def probe(cell,name,layer,x,y,direction=None):
        nonlocal external
        island=E.net_at(layer-4,x,y)
        if island<0:missing.append([cell,name,layer,x,y])
        if name in ('VDD','VSS'):
            power[name].append(island)
            return
        if cell=='PIN':external+=1
        p=(cell,name)
        b=ids.pop(p,None)
        if b is None:
            assert direction=='OUTPUT',p
            unbound.append(p)
            b=-len(unbound)
        endpoints[b].append([cell,name,island])
    point=(I*4)()
    for n in range(E.label_count(-1)):
        name=E.label(-1,n,point).decode().replace('\\','')
        layer,dt,x,y=point
        assert layer in metal and dt==2
        probe('PIN',name,layer//10,x,y)
    assert external==12032 and sum(map(len,power.values()))==3053
    for inst,macro,x,y,orientation in instances(root/'build/npu_strip.def'):
        assert types.pop(inst)==macro
        path=root/'refs'/(macro+'.lef')
        w,h=dimensions(path)
        for name,direction,kind,l,(a,b,u,v) in lef(path):
            xx=4*x+2*(a+u)
            yy=4*y+(2*(b+v) if orientation=='N' else 4*h-2*(b+v))
            probe(inst,name,int(l[1]),xx,yy,direction)
    print('PROBED',len(endpoints),'EXTRA',unbound[:4],len(unbound),'ABSENT',len(ids),list(ids)[:3],flush=True)
    assert not types and not ids and len(unbound)==2
    del ids
    combined=defaultdict(list)
    opens=[]
    clocks=[]
    for bit,points in endpoints.items():
        visited=sorted({q[-1] for q in points})
        entry=dict(bit=bit,terminals=points,components=len(visited))
        if len(visited)!=1 or -1 in visited:opens.append(entry)
        if any(cell=='u_spine' and pin.startswith('ck_t[') for cell,pin,_ in points):clocks.append(entry)
        for component in visited:
            if component>=0:combined[component].append(bit)
    assert len(clocks)==2 and sum(map(len,power.values()))==4947
    for key,items in power.items():
        for component in set(items):
            if component>=0:combined[component].append(key)
    shorts=[dict(island=n,signals=signals,points=[endpoints.get(k,k) for k in signals])
            for n,signals in combined.items() if len(signals)>1]
    pieces=set()
    bylayer=[]
    for k in range(5):
        n=E.polygon_nets(k,None)
        buf=(I*(5*n))()
        assert E.polygon_nets(k,buf)==n
        pieces.update(buf[::5])
        bylayer.append(n)
    assert sum(bylayer)==count and set(combined)<=pieces
    result=dict(scope='Actual parent GDS with child terminals only',gds_sha256=digest,
                synthesized_sha256=sha(root/'check/synth.json'),probes=157128+len(unbound),
                logical_nets=78988,paired=78140,external=external,unconnected_outputs=unbound,
                polygons_M4_to_M8=bylayer,components=len(pieces),unsupported_cuts=list(bad),
                opens=len(opens),shorts=len(shorts),missing_metal=len(missing),
                isolated_islands=len(pieces-set(combined)),supplies={k:len(set(ids)) for k,ids in power.items()},
                power_probes=sum(map(len,power.values())),clocks=clocks,open_examples=opens[:10],
                short_examples=shorts[:10],missing_examples=missing[:10])
    return result


if __name__=='__main__':
    if not __debug__:raise RuntimeError('requires assertions')
    root=Path(sys.argv[1])
    stem=sys.argv[2]
    report=extract(root,stem)
    (root/'check'/(stem+'_extracted.json')).write_text(json.dumps(report,indent=2)+'\n')
    print('RESULT',stem,{k:report[k] for k in ('opens','shorts','missing_metal','isolated_islands','supplies')})
