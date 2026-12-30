"""Assess geometric eligibility for a larger enable driver using the unchanged DEF."""
import hashlib,json,sys,re
from collections import defaultdict
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[4]/'postroute/address/clock'))
from sites import cells

here=Path(__file__).resolve().parents[4]/"postroute/address"
def test(lef,stream,check):
    db=here/'measured/clock'
    records=json.loads((db/'enable.json').read_text())
    selected={r['driver'].split('/')[0]:net for net,r in records['nets'].items() if r['cell']=='BUFx2'}
    masters=cells(lef)
    sizes={k:round(float(re.search(r'SIZE ([0-9.]+) BY ',v)[1])*1000) for k,v in re.findall(r'^MACRO (\S+)\s*(.*?)^END \1\b',lef.read_text(),re.M|re.S)}
    loc={}
    neighbors={}
    pins=defaultdict(dict)
    vias=defaultdict(list)
    H=hashlib.sha256()
    selected_net=None
    in_cells=False
    in_nets=False
    for raw in stream:
        H.update(raw)
        if raw.startswith(b'COMPONENTS '):in_cells=True
        if raw.startswith(b'END COMPONENTS'):in_cells=False
        if raw.startswith(b'NETS '):in_nets=True
        if raw.startswith(b'END NETS'):in_nets=False
        if in_cells and raw.startswith(b'    - '):
            fields=raw.decode().split()
            inst,cell=fields[1:3]
            j=fields.index('(')
            x,y=map(int,fields[j+1:j+3])
            if inst in selected:
                orient=fields[j+4]
                assert orient in ('N','FS') and cell=='BUFx2_ASAP7_75t_R'
                loc[inst]=(x,y,orient)
            if 562000<x<588000 and 1250000<y<1286000:
                assert (x,y) not in neighbors
                neighbors[x,y]=(inst,cell)
        elif in_nets:
            line=raw.decode()
            if line.startswith('    - '):selected_net=None;net=line.split()[1]
            if '( _1' in line:
                for inst,pin in re.findall(r'\( (_\d+_) ([AY]) \)',line):
                    if inst in selected:
                        assert pin not in pins[inst]
                        pins[inst][pin]=net
                        selected_net=net
            if selected_net and ' VIA12' in line:
                vias[selected_net].append(tuple(map(int,re.search(r'\( (\d+) (\d+) \) VIA12',line).groups())))
    assert H.hexdigest()==check and len(selected)==6 and set(selected)==set(loc)==set(pins)
    results=[]
    for inst,output in sorted(selected.items()):
        x,y,orient=loc[inst]
        assert pins[inst]['Y']==output and 'A' in pins[inst]
        old=masters['BUFx2_ASAP7_75t_R']
        nearby=neighbors[x+old[0],y]
        def hits(master,port,point,delta=0):
            i,j=point
            return any(a+delta<=i<=c-delta and b+delta<=j<=d-delta for a,b,c,d in master[2][port])
        points={}
        for port,net in pins[inst].items():
            raw=[(a-x,b-y if orient=='N' else 270-(b-y)) for a,b in vias[net]]
            points[port]=[pt for pt in raw if hits(old,port,pt)]
            assert points[port],(inst,port,raw)
        options=[]
        for typ in ['BUFx3','BUFx4','BUFx4f','BUFx5']:
            m=masters[typ+'_ASAP7_75t_R']
            diff=m[0]-old[0]
            available=sizes[nearby[1]]
            eligible=all(hits(m,p,z) for p,arr in points.items() for z in arr)
            full=all(hits(m,p,z,9) for p,arr in points.items() for z in arr)
            options.append(dict(cell=typ,extra_nm=diff,decap_width_nm=available,centres_preserved=eligible,all_cuts_inside=full))
        print(inst,output,nearby[1].split('_')[0],points,[o['cell'] for o in options if o['centres_preserved']])
        results.append(dict(instance=inst,output=output,location_nm=(x,y),orientation=orient,adjacent_right=nearby,existing_via_centres_nm=points,options=options))
    doc=dict(scope='Same origin and orientation. V1 centre overlap is necessary for this screen. Placement, power, RC and via attachment require independent checks.',def_sha256=check,lef_sha256=hashlib.sha256(lef.read_bytes()).hexdigest(),buffers=results)
    (Path(sys.argv[3])/'landing.json').write_text(json.dumps(doc,indent=2)+'\n')
if __name__=='__main__':test(Path(sys.argv[1]),sys.stdin.buffer,sys.argv[2])
