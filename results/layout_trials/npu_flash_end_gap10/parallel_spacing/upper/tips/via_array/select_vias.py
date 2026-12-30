"""Enumerate the OR3x1 Y contacts on both row orientations at local (279,45) nm."""
from pathlib import Path
from collections import Counter
import sys
import json
import re
if not __debug__:
    raise RuntimeError('Assertions required')


def analyze(path):
    cells={}
    contacts={}
    stats=Counter()
    with path.open() as f:
        for s in f:
            if s.startswith('NETS '):
                assert s=='NETS 29430 ;\n'
                break
            if ' OR3x1_ASAP7_75t_R ' in s:
                _,inst,_,_,_,_,x,y,_,o,_=s.split()
                assert o in ['N','FS'] and inst not in cells
                cells[inst]=(int(x),int(y),o)
        assert len(cells)==195
        for s in f:
            if s.startswith('END NETS'):
                break
            if not s.startswith('    - '):
                continue
            name=s.split()[1]
            text=s
            while not text.endswith(';\n'):
                text+=next(f)
            active=[i for i in re.findall(r'\( (\S+) Y \)',text) if i in cells]
            if not active:
                continue
            assert len(active)==1
            inst=active[0]
            a,b,o=cells[inst]
            for xx,yy in re.findall(r'M1 \( (\d+) (\d+) \) VIA12\b',text):
                x,y=int(xx),int(yy)
                dx=x-a
                dy=(y-b) if o=='N' else (b+270-y)
                if 244<=dx<=320 and 0<=dy<=270:
                    stats[dx,dy]+=1
                if (dx,dy)!=(279,45):
                    continue
                assert name not in contacts
                ends=[]
                for m,n in re.findall(r'M2 \( (\d+) '+yy+r' \) \( (\d+) \* \)',text):
                    if x in (int(m),int(n)):
                        ends.append(int(n) if int(m)==x else int(m))
                stacked=f'M2 ( {x} {y} ) VIA23' in text
                assert int(stacked)+len(ends)==1,(name,stacked,ends)
                pieces=[r.strip() for r in text.splitlines() if 'M2 ( '+xx+' '+yy+' ) RECT' in r]
                contacts[name]=dict(instance=inst,center_nm=[x,y],orient=o,opposite_nm=x if stacked else ends[0],
                                       stacked=stacked,rect=pieces,shape_count=len(text.splitlines())-1)
    assert len(contacts)==52 and len({d['instance'] for d in contacts.values()})==52
    print(len(cells),'gates',len(contacts),'matches',Counter((r['stacked'],bool(r['rect'])) for r in contacts.values()))
    return contacts


if __name__=='__main__':
    d=analyze(Path(sys.argv[1]))
    where=Path(sys.argv[2])
    points={n:[r['instance'],*r['center_nm'],r['orient']] for n,r in d.items()}
    if (where/'candidates.json').exists():
        assert points==json.loads((where/'candidates.json').read_text())
    else:
        (where/'candidates.json').write_text(json.dumps(points,indent=1)+'\n')
    (where/'routes.json').write_text(json.dumps(d,indent=1)+'\n')
