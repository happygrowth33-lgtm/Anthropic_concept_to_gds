"""Match each added rectangle to an existing routed point on the same DEF net.
Only new RECT clauses and the two 1 nm cap trims are allowed. Keep port,
component, via and connectivity statements byte-identical.
"""
from pathlib import Path
from collections import defaultdict,Counter
import json
import re
import sys
import hashlib
from trial import TRIMS

LINE=re.compile(r'(?:\+ (?:ROUTED|FIXED)|NEW) M(\d+) \( (\d+) (\d+)(?: -?\d+)? \) (?:\( (\d+|\*) (\d+|\*)(?: -?\d+)? \)|VIA(\d)(\d)|RECT)')
NET=re.compile(r'^    - (\S+) ')
def normal(name):return name.replace('\\','')

def points(lines):
    found=set()
    for line in lines:
        m=LINE.search(line)
        if not m:continue
        lay,x,y,u,v,v1,v2=m.groups()
        x,y=int(x),int(y)
        found.add((int(lay)*10,x,y))
        if u:
            found.add((int(lay)*10,x if u=='*' else int(u),y if v=='*' else int(v)))
        elif v1:
            for via in [v1,v2]:found.add((int(via)*10,x,y))
    return found

def edit(net,body,changes,log,fixes):
    anchors=points(body)
    addition=[]
    for m in changes:
        layer=m['layer']
        x,y,r,t=m['box']
        candidates=[]
        for k,a,b in anchors:
            if k!=layer:continue
            along,cross=(a,b) if layer==40 else (b,a)
            if cross!=m['track'] or not m['old'][0]<=along<=m['old'][1]:continue
            candidates.append((abs(along-m['old_end']),a,b))
        if not candidates:raise ValueError((net,layer,m))
        distance,a,b=min(candidates)
        assert distance<=130,(net,layer,distance)
        addition.append(f'      NEW M{layer//10} ( {a} {b} ) RECT ( {x-a} {y-b} {r-a} {t-b} ) ')
        log.append(dict(net=net,anchor=[a,b],distance=distance,box=m['box'],layer=layer))
    block=''.join(body)
    for key,x,y in TRIMS:
        if key!=net:continue
        old=f'NEW M4 ( {x} {y} ) RECT ( 20 -12 53 12 )'
        assert block.count(old)==1 and (40,x,y) in anchors
        block=block.replace(old,old.replace(' 53 ',' 52 '))
        fixes.add(net)
    assert block.endswith(' ;\n'),block[-60:]
    if addition:block=block[:-3]+'\n'+'\n'.join(addition)+' ;\n'
    return block

def main(source,plan,out):
    patches=defaultdict(list)
    items=json.loads(plan.read_text())
    for m in items:patches[m['net']].append(m)
    for key,_,_ in TRIMS:patches[key]
    selected=set(patches)
    trimmed=set()
    log=[]
    name=None
    state=False
    sample=[]
    seen=set()
    with source.open() as f,(out/'trial.def.tmp').open('w') as target:
        for line in f:
            if line.startswith('NETS '):
                assert line=='NETS 29430 ;\n'
                state=True
            elif line.startswith('END NETS'):
                state=False
            if state:
                label=NET.match(line)
                if label:
                    assert name is None
                    key=normal(label[1])
                    if key in selected:
                        assert key not in seen
                        name=key
                        body=[]
                if name:
                    body.append(line)
                    if line.rstrip().endswith(';'):
                        block=edit(name,body,patches[name],log,trimmed)
                        target.write(block)
                        seen.add(name)
                        route=block.index('      + ROUTED ')
                        sample.append(f'    - n{len(sample)} + USE SIGNAL\n'+block[route:])
                        name=None
                    continue
            target.write(line)
    assert name is None and seen==selected,(list(selected-seen)[:4],len(seen))
    assert trimmed=={t[0] for t in TRIMS} and len(log)==len(items)
    sample_text='VERSION 5.8 ;\nDIVIDERCHAR "/" ;\nBUSBITCHARS "[]" ;\nDESIGN trial ;\nUNITS DISTANCE MICRONS 1000 ;\nDIEAREA ( 0 0 ) ( 649728 1346544 ) ;\n'
    sample_text+=f'NETS {len(sample)} ;\n'+''.join(sample)+'END NETS\nEND DESIGN\n'
    (out/'sample.def').write_text(sample_text)
    (out/'anchors.json').write_text(json.dumps(log,indent=1))
    assert not (out/'6_final.def').exists()
    (out/'trial.def.tmp').rename(out/'6_final.def')
    print('DEF_ADDED',len(log),'TRIMMED',len(trimmed),'NETS',len(seen),'MAX_ANCHOR_NM',max(a['distance'] for a in log))
if __name__=='__main__':main(*map(Path,sys.argv[1:]))
