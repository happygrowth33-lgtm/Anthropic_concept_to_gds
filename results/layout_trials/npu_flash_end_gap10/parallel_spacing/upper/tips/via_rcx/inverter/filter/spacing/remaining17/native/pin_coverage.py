"""Audit every planned pin against the emitted LEF, including unique coverage."""
from collections import Counter,defaultdict
from pathlib import Path
import csv,json,re,sys
if not __debug__:raise SystemExit(2)
base,lef,target=map(Path,sys.argv[1:])
sys.path.insert(0,str(base.resolve()))
import pin_sides as ps
design='npu_flash_end'
file=base/'pins'/f'{design}.txt'
report=target/'pin_windows.json'
assert ps.main(design,str(lef),str(report))
scope=json.loads(report.read_text())
assert scope['plan']==file.name and scope['wrong']==0
size,pins,supplies=ps.read_lef(lef)
bits=defaultdict(list)
for name in pins:
    m=re.fullmatch(r'(.*)\[(\d+)\]',name)
    bits[m[1] if m else name].append(int(m[2]) if m else None)
for values in bits.values():values.sort(key=lambda i:i or 0)
seen=Counter()
rows=[]
for idx,line in enumerate(file.read_text().splitlines(),1):
    spec=line.split('#')[0].split()
    if not spec:continue
    side,metal,a,b,*ports=spec
    a,b=sorted(map(float,[a,b]))
    count=0
    for port in ports:
        names=ps.ports(port,bits)
        assert names,port
        for name in names:
            seen[name]+=1
            count+=1
            assert len(pins[name])==1
            rect=pins[name][0]
            assert side==ps.side_of(size,rect) and metal==rect[0]
            xy=(rect[1]+rect[3])/2 if side in ('top','bottom') else (rect[2]+rect[4])/2
            margin=round(min(xy-a,b-xy),6)
            assert margin>=-0.1
            rows.append([idx,side,metal,name,round(a,6),round(b,6),round(xy,6),margin])
    assert count>0
assert seen==Counter(pins.keys()) and len(seen)==scope['pins']==6593
with (target/'pin_positions.csv').open('w',newline='') as f:
    out=csv.writer(f,lineterminator='\n')
    out.writerow(['window','side','layer','pin','lo_um','hi_um','center_um','margin_um'])
    out.writerows(rows)
scope.update(windows=len({r[0] for r in rows}),unique_pins=len(seen),tolerance_um=0.1,
             min_margin_um=min(r[-1] for r in rows),outside_nominal=sum(r[-1]<0 for r in rows))
report.write_text(json.dumps(scope,indent=1)+'\n')
print('COVERAGE',scope['windows'],scope['unique_pins'],scope['min_margin_um'],scope['outside_nominal'])
