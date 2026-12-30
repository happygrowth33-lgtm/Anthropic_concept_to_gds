"""Test if every existing V1 cut on selected clock buffers lands on the same pin after a same-footprint swap."""
import re,sys,json,hashlib
from pathlib import Path
from collections import defaultdict,Counter

def cells(path):
    masters={}
    for group in re.finditer(r'^MACRO ((?:HB[0-9]xp67|BUFx[0-9]+f?)_ASAP7_75t_R)\s*(.*?)^END \1\b',path.read_text(),re.M|re.S):
        name,text=group.groups()
        w,h=re.search(r'SIZE ([\d.]+) BY ([\d.]+)',text).groups()
        def rects(txt):
            return [tuple(round(float(x)*1000) for x in a) for a in re.findall(r'RECT ([\d.-]+) ([\d.-]+) ([\d.-]+) ([\d.-]+) ;',txt)]
        pins={k:rects(txt) for k,txt in re.findall(r'^  PIN (A|Y|VDD|VSS)\n(.*?)^  END \1',text,re.M|re.S)}
        assert set(pins)=={'A','Y','VDD','VSS'}
        masters[name]=(round(float(w)*1000),round(float(h)*1000),pins)
    assert len(masters)>12
    return masters

def uses(defpath,lib):
    masters=cells(lib)
    changes={'HB4xp67':'BUFx4','BUFx4':'HB4xp67','BUFx4f':'BUFx5','BUFx2':'HB2xp67','BUFx3':'HB3xp67'}
    suffix='_ASAP7_75t_R'
    changes={k+suffix:v+suffix for k,v in changes.items()}
    instances={}
    net_of=defaultdict(dict)
    netvias=defaultdict(list)
    net=''
    with defpath.open() as f:
        for line in f:
            if line.startswith('COMPONENTS '):break
        for line in f:
            if line.startswith('END COMPONENTS'):break
            if not line.startswith(('    - cp_d_','    - extra_clk_')):continue
            name,cell=line.split()[1:3]
            if cell not in changes:continue
            old=masters[cell]
            new=masters[changes[cell]]
            assert old[:2]==new[:2] and old[2]['VSS']==new[2]['VSS'] and old[2]['VDD']==new[2]['VDD']
            x,y,orient=re.search(r'\+ PLACED \( (\d+) (\d+) \) (N|FS) ;',line).groups()
            instances[name]=(cell,int(x),int(y),orient)
        for line in f:
            if line.startswith('NETS '):break
        for line in f:
            if line.startswith('END NETS'):break
            if line.startswith('    - '):
                net=line.split()[1];interesting=False
            if 'cp_d_' in line or 'extra_clk_' in line:
                for name,port in re.findall(r'\( ((?:cp_d_|extra_clk_)\w+) ([AY]) \)',line):
                    if name not in instances:continue
                    assert port not in net_of[name]
                    net_of[name][port]=net
                    interesting=True
            if interesting and ' VIA12' in line:
                xy=tuple(map(int,re.search(r'\( (\d+) (\d+) \) VIA12',line).groups()))
                netvias[net].append(xy)
    result=[]
    assert len(instances)==len(net_of)>15
    for name,(cell,x,y,orient) in instances.items():
        def coords(v):
            return [v[0]-x,v[1]-y if orient=='N' else 270-(v[1]-y)]
        def fits(pin,new,v,delta=0):
            u,w=coords(v)
            m=changes[cell] if new else cell
            # Existing routing can land on a pin edge with a metal enclosure.
            # Record full enclosure separately. A centre hit only qualifies for a timing screen.
            return any(a<=u-delta and b<=w-delta and c>=u+delta and d>=w+delta for a,b,c,d in masters[m][2][pin])
        ok=True
        sides={}
        for pin in ['A','Y']:
            net=net_of[name][pin]
            vs=[v for v in netvias[net] if fits(pin,False,v)]
            assert vs,(name,pin,net,netvias[net],list(map(coords,netvias[net])))
            legal=all(fits(pin,True,v) for v in vs)
            sides[pin]=dict(net=net,access_nm=vs,local_nm=list(map(coords,vs)),centre_hit=legal,
                            original_full_cut=all(fits(pin,False,v,9) for v in vs),
                            replacement_full_cut=all(fits(pin,True,v,9) for v in vs))
            ok=ok and legal
        result.append(dict(name=name,cell=cell,replacement=changes[cell],x=x,y=y,orientation=orient,screenable=ok,pins=sides))
    return result
if __name__=='__main__':
    defpath,lib,out=map(Path,sys.argv[1:])
    rows=uses(defpath,lib)
    out.write_text(json.dumps(rows,indent=2)+'\n')
    print('CENTRE_HITS',sum(r['screenable'] for r in rows),len(rows))
    for branch in ['lane0','lane1','lane2','lane3','link','adapter','band0','band1','band2']:
        rs=[r for r in rows if '_'+branch+'_' in r['name'] and r['screenable']]
        print(branch,[(r['name'].split('_')[-1],r['cell'].split('_')[0]) for r in rs][:12])
