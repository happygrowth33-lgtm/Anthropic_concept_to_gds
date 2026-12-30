"""Cross-check child abstract terminal geometry against ODB and the previous plan."""
from pathlib import Path
from decimal import Decimal
import json, csv, sys, re, hashlib
from collections import defaultdict, Counter

def nm(s):
    x = Decimal(s)*1000
    if x!=int(x):
        raise ValueError("coordinates off grid")
    return int(x)

def abstract(p):
    text=p.read_text()
    size=re.search(r'  SIZE ([.\d]+) BY ([.\d]+) ;',text)
    pins={}
    for section in re.split(r'^  PIN ',text,flags=re.M)[1:]:
        name=section.split()[0]
        body=section.split('\n  END '+name+'\n')[0]
        direction=re.search('DIRECTION (\\w+)',body)[1]
        shapes=[]
        layer=None
        for line in body.splitlines():
            words=line.split()
            if not words: continue
            if words[0]=='LAYER': layer=words[1]
            elif words[0]=='RECT': shapes.append((layer, *[nm(v) for v in words[1:5]]))
        assert name not in pins and shapes and layer, name
        pins[name]=(direction,sorted(shapes))
    return [nm(v) for v in size.groups()],pins

def check(name,old,base):
    size,plan=abstract(old/(name+'.lef'))
    newsize,actual=abstract(base/(name+'.lef'))
    assert size==newsize and plan.keys()==actual.keys(),(size,newsize,list(plan.keys()^actual.keys())[:10])
    raw=defaultdict(list)
    with (base/'terminals.tsv').open() as f:
        for p in csv.DictReader(f,delimiter='\t'):
            raw[p['pin']].append((p['layer'],*[int(p[k]) for k in ['xlo','ylo','xhi','yhi']]))
            assert p['dir']==actual[p['pin']][0]
    assert raw.keys()==actual.keys()
    changed={}
    for pin,(io,coords) in actual.items():
        assert coords==sorted(raw[pin]),pin
        assert io==plan[pin][0],pin
        if coords!=plan[pin][1]:changed[pin]=dict(plan=plan[pin][1],current=coords)
        for layer,x,y,u,v in coords:
            assert 0<=x<u<=size[0] and 0<=y<v<=size[1],(pin,layer,x,y,u,v)
    supplies={s:len(actual[s][1]) for s in ['VDD','VSS']}
    summary=dict(child=name,dimensions_nm=size,terminals=len(actual),directions=Counter(io for io,coords in actual.values()),
                 power_shapes=supplies,delta_signal_pins=len(changed.keys()-supplies.keys()),changed_supplies=sorted(changed.keys()&supplies.keys()),
                 disagree_with_odb=0,reference_lef_sha256=hashlib.sha256((old/(name+'.lef')).read_bytes()).hexdigest(),
                 current_lef_sha256=hashlib.sha256((base/(name+'.lef')).read_bytes()).hexdigest())
    lib=base/(name+'_typ.lib')
    if lib.exists() and (base/'checked').exists():
        text=lib.read_text()
        pins={p.strip('"') for p in re.findall(r'^\s+pin\s*\(([^)]+)\)',text,re.M)}
        # OpenROAD emits VDD and VSS as zero-load pins in the timing model.
        assert pins==actual.keys(),(len(pins),sorted(pins^actual.keys())[:10])
        summary.update(liberty_pins=len(pins),liberty_signal_pins=len(pins-supplies.keys()),timing_groups=len(re.findall(r'\btiming\s*\(',text)),
                       liberty_sha256=hashlib.sha256(lib.read_bytes()).hexdigest())
    for key,obj in [('port_check',summary),('changed_pins',changed)]:
        (base/(key+'.json')).write_text(json.dumps(obj,indent=2)+'\n')
    print(name,summary['terminals'],summary['delta_signal_pins'],summary['changed_supplies'],summary.get('liberty_pins'))
    return summary

if __name__=='__main__':
    name=sys.argv[1]
    suffix=Path(name)/'results/asap7'/name/'base'
    check(name,Path(sys.argv[2])/suffix,Path(sys.argv[3])/suffix)
