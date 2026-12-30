"""Extract signal islands from the saved GDS and check every Yosys bit, including unused outputs."""
from pathlib import Path
from collections import Counter,defaultdict
import ctypes as ct
import json
import sys
import mdrc
from arrays import sha

I=ct.c_int32
E=mdrc.E


def expand(label,bits):
    assert all(type(b)==int for b in bits)
    for i,b in enumerate(bits):
        yield label if len(bits)==1 else f'{label}[{i}]',b


def expected(path):
    m=json.loads(path.read_text())['modules']['npu_channel']
    cells=m['cells']
    assert {k:v['type'] for k,v in cells.items()}=={'u_strip':'npu_strip','u_flash':'npu_flash_end'}
    nets=defaultdict(list)
    for p,port in m['ports'].items():
        assert not port.get('offset') and not port.get('upto')
        for label,b in expand(p,port['bits']):nets[b].append(('PIN',label))
    for who,c in cells.items():
        for p,bits in c['connections'].items():
            for label,b in expand(p,bits):nets[b].append((who,label))
    pins={p:b for b,endpoints in nets.items() for p in endpoints}
    assert len(nets)==14346 and len(pins)==sum(map(len,nets.values()))==28404
    assert Counter(tuple(sorted(x[0] for x in group)) for group in nets.values()).get(('u_flash','u_strip'))==2230
    assert sum(len(t)==1 for t in nets.values())==288
    return nets,pins


def inspect(file,model,folder):
    nets,ids=expected(model)
    assert mdrc.open_gds(str(file))==.00025 and E.gds_top()==b'npu_channel_parent_trial'
    # No V7 occurs in this GDS. The independent rail check covers M8 to M9.
    metal=(I*4)(40,50,60,70)
    vias=(I*3)(45,55,65)
    bad=(I*3)()
    count=E.net_extract(metal,vias,4,None,0,bad)
    geom={}
    labels=(I*4)()
    for index in range(E.label_count(-1)):
        name=E.label(-1,index,labels).decode().replace(chr(92),'')
        layer,dt,x,y=labels
        assert dt==2
        if layer==90:
            assert name in ('VDD','VSS')
            continue
        assert layer in metal and ('PIN',name) not in geom
        geom['PIN',name]=E.net_at(layer//10-4,x,y)
    assert len(geom)==11828
    for key,name,offset in [('u_strip','npu_strip',0),('u_flash','npu_flash_end',6598848)]:
        for row in (folder/'fix'/(name+'.txt')).read_text().splitlines():
            if not row.startswith('PORT '):continue
            _,pin,_,level,*vals=row.split()
            x,y,u,v=map(int,vals)
            assert (key,pin) not in geom
            geom[key,pin]=E.net_at(int(level[1])-4,2*(x+u),2*(y+v+2*offset))
    omitted={('u_strip','dl_v_o')}|{('u_strip',f'dl_d_o[{i}]') for i in range(2048)}
    assert len(geom)==30453 and set(ids)<=geom.keys()
    assert geom.keys()-ids.keys()==omitted
    # Check each otherwise unused downlink terminal as its own net so that a
    # short between two unused pins or to a live pin cannot pass unnoticed.
    for i,key in enumerate(sorted(omitted),1):
        nets[-i]=[key]
    per_piece=defaultdict(set)
    disconnected=0
    for b,pins in nets.items():
        places={geom[p] for p in pins}
        if len(places)!=1 or -1 in places:disconnected+=1
        for q in places:
            if q>=0:per_piece[q].add(b)
    mixed=sum(len(b)>1 for b in per_piece.values())
    islands=set()
    shapes=[]
    for k in range(4):
        n=E.polygon_nets(k,None)
        vec=(I*(5*n))()
        assert E.polygon_nets(k,vec)==n
        islands.update(vec[::5])
        shapes.append(n)
    assert sum(shapes)==count and set(per_piece)<=islands
    return dict(scope='M4 through M7 at parent level, including child pin metal only',
                gds_sha256=sha(file),yosys_json_sha256=sha(model),
                signal_nets=len(nets)-len(omitted),internal_pairs=2230,external_ports=11828,
                single_output_nets=288,unconnected_child_outputs=len(omitted),
                checked_terminals=len(geom),components=len(islands),polygons_M4_to_M7=shapes,
                opens=disconnected,shorts=mixed,unsupported_cuts=sum(bad),
                missing_metal=sum(q<0 for q in geom.values()),isolated_metal=len(islands-per_piece.keys()))


def clean(result):
    return not any(result[key] for key in ['opens','shorts','unsupported_cuts','missing_metal','isolated_metal'])


if __name__=='__main__':
    if not __debug__:raise ValueError('enable assertions')
    work,folder=map(Path,sys.argv[1:3])
    trial=work/'npu_channel_parent.gds'
    assert sha(trial)==json.loads((work/'stream.json').read_text())['sha256']
    metrics=inspect(trial,work/'synth.json',folder)
    print(metrics)
    (work/'signals.json').write_text(json.dumps(metrics,indent=2)+'\n')
    assert clean(metrics) and metrics['components']==16395
    print('CHANNEL_SIGNALS_OK',metrics['checked_terminals'],metrics['signal_nets'])
