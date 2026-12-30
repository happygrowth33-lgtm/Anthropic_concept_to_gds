"""Audit the actual channel DEF arrays against the child M8 and parent M9 power pins.

This verifies the upper-level topology. The individual cut count is computed
from the DEF ROWCOL definitions. No IR, electromigration or signoff claim.
"""
from collections import Counter
import json
import re
import sys
from pathlib import Path

SUPPLY={'VDD':'POWER','VSS':'GROUND'}


def check(folder):
    rails={}
    for cell,offset in [('npu_strip',0),('npu_flash_end',6598848)]:
        for record in (folder/(cell+'.rails')).read_text().splitlines():
            name,*xy=record.split()
            x,lo,u,hi=map(int,xy)
            y=offset+(lo+hi)//2
            assert hi-lo==480 and y not in rails and name in SUPPLY
            rails[y]=(name,x,u)
    ys=sorted(rails)
    assert len(ys)==3676 and min(b-a for a,b in zip(ys,ys[1:]))>=2160
    layout=folder/'fix/npu_channel_trial.def'
    # Inspect every actual M9 stripe and every array type first. Retain the
    # special pin polygons and verify exact coverage in the parent coordinates.
    via={}
    columns={}
    pins={}
    with layout.open() as fd:
        for line in fd:
            if '+ VIARULE ' in line:
                row=re.fullmatch(r'\s*- (\S+) \+ VIARULE M9_M8 \+ CUTSIZE 40 40\s+\+ LAYERS M8 V8 M9\s+\+ CUTSPACING 57 57\s+\+ ENCLOSURE (\d+) 26 (\d+) 20\s+\+ ROWCOL 5 (\d+)\s*;\s*',line)
                assert row,line
                enc_a,enc_b,n=map(int,row.groups()[1:])
                assert enc_a==enc_b
                w=(n-1)*97+40+2*enc_a
                assert (w,n) in [(1600,17),(1529,16)]
                via[row[1]]=(w,n*5)
            if line.startswith('PINS '):
                break
        assert len(via)==2
        for line in fd:
            if line.startswith('END PINS'):
                break
            if '+ SPECIAL ' not in line:
                continue
            name=line.split()[1]
            assert '+ USE '+SUPPLY[name] in line
            boxes=[]
            for edge in fd:
                if '+ LAYER M9' in edge:
                    boxes.append(tuple(map(int,re.findall(r'-?\d+',edge.split('M9')[1]))))
                if '+ FIXED' in edge:
                    ax,ay=map(int,re.findall(r'-?\d+',edge))
                    break
            pins[name]={(ax+x,ay+y,ax+u,ay+v) for x,y,u,v in boxes}
        for line in fd:
            if line.startswith('END SPECIALNETS'):
                break
            if line.startswith('    - '):
                name=line.split()[1]
                assert line.strip()==f'- {name} ( PIN {name} ) ( * {name} ) + USE {SUPPLY[name]}'
            if 'M9 1600 ' in line:
                row=re.search(r'M9 1600 \+ SHAPE STRIPE \( (\d+) 0 \) \( (\d+) 7945290 \)',line)
                assert row and row[1]==row[2]
                x=int(row[1])
                assert x not in columns
                columns[x]=name
    assert set(pins)==set(SUPPLY)
    assert len(columns)==216 and sorted(columns)==list(range(1000,649000,3000))
    for name in SUPPLY:
        full={(x-800,0,x+800,7945290) for x,owner in columns.items() if owner==name}
        assert len(full)==108 and full<=pins[name]
        assert all(any(u<=l<r<=v and 0<=b<t<=7945290 for u,_,v,_ in full)
                   for l,b,r,t in pins[name])
    # Each same-net crossing must be covered exactly once. A compact row
    # bitmap catches duplicates and omissions even when total counts match.
    col_bits={x:1<<i for i,x in enumerate(sorted(columns))}
    want={k:sum(col_bits[x] for x,net in columns.items() if net==k) for k in SUPPLY}
    seen={y:0 for y in ys}
    counts=Counter()
    cuts=Counter()
    rule=re.compile(r'(?:\+ ROUTED|NEW) M8 0 \+ SHAPE STRIPE \( (\d+) (\d+) \) (\S+)')
    with layout.open() as fd:
        for line in fd:
            if line.startswith('SPECIALNETS '):
                assert line.strip()=='SPECIALNETS 2 ;'
                break
        for line in fd:
            if line.startswith('END SPECIALNETS'):
                break
            line=line.strip().rstrip(';').strip()
            if line.startswith('- '):
                name=line.split()[1]
                continue
            if 'M9 1600 ' in line:
                continue
            m=rule.fullmatch(line)
            assert m,line
            x,y=int(m[1]),int(m[2])
            center=1000+3000*round((x-1000)/3000)
            owner,a,b=rails[y]
            assert columns[center]==owner==name
            left,right=max(a,center-800),min(b,center+800)
            w,n=via[m[3]]
            assert left+right==2*x and right-left in (w,w+1)
            assert y>=240 and y+240<=7945290 and not seen[y]&col_bits[center]
            seen[y]|=col_bits[center]
            counts[name]+=1
            cuts[name]+=n
    assert all(seen[y]==want[rails[y][0]] for y in ys)
    result={'scope':'M8 child rail to M9 parent strap, DEF topology and overlap only',
            'm8_rails':len(ys),'m9_stripes':len(columns),'v8_arrays':dict(counts),
            'v8_cuts_from_rowcol':dict(cuts),'supply_components':{k:1 for k in SUPPLY},
            'missing_crossings':0,'duplicate_crossings':0,'mixed_supply_arrays':0}
    (folder/'power_check.json').write_text(json.dumps(result,indent=2)+'\n')
    print(result)


if __name__=='__main__':
    check(Path(sys.argv[1]))
