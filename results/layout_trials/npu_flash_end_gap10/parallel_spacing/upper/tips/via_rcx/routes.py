"""Translate the verified V53 DEF into complete OpenDB routes for its 53 changed signals.
Check the old/new via, all other primitives, all net headers and every proposed M2 segment.
"""
from pathlib import Path
import sys, csv, json, hashlib
from collections import Counter

if not __debug__:
    raise ValueError('Assertions required')

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[2]/'extracted'))
from paths import nets,primitive,digest

def routes(record):
    head,body=record.split("      + ROUTED ")
    assert head.rstrip().endswith('+ USE SIGNAL')
    return head,body,[primitive(x) for x in ('      + ROUTED '+body.removesuffix(' ;\n')).splitlines()]

def check(wires,old,new,y):
    a,b=wires
    before,after=Counter(a),Counter(b)
    minus,plus=before-after,after-before
    for counts,x in ((minus,old),(plus,new)):
        item=('M1',x,y,'via','VIA12','','','')
        assert counts.pop(item)==1
    assert sum(plus.values())==1 and sum(minus.values()) in (0,1)
    def other(wire,x):
        m,u,v,k,i,j,s,t=wire
        assert m=='M2' and k=='wire' and v==j==y and x in (u,i) and s==t==''
        return u if i==x else i
    end=other(next(iter(plus)),new)
    if minus:
        assert other(next(iter(minus)),old)==end
    else:
        assert end==old
        assert any(p[:5]==('M2',old,y,'via','VIA23') for p in a)
    return abs(end-old),abs(end-new)

def build(e4,proposed,out):
    with (HERE.parent/'via_array/measured/locations.csv').open(encoding='utf-8-sig') as f:
        info=list(csv.reader(f))[1:]
    wanted={row[0]:row for row in info}
    assert len(info)==len(wanted)==53
    with e4.open() as f:
        header=[next(f) for _ in range(6)]+['COMPONENTS 0 ;\nEND COMPONENTS\nNETS 53 ;\n']
    fixtures=[header.copy(),header.copy()]
    jobs=[]
    checked={}
    count=0
    for (n,a),(nb,b) in zip(nets(e4),nets(proposed),strict=True):
        assert n==nb
        count+=1
        if a==b:
            assert n not in wanted
            continue
        item=wanted[n]
        assert n not in checked and '( '+item[1]+' Y )' in a
        h,body,old=routes(a)
        h2,body2,new=routes(b)
        assert h==h2
        x,j,y=map(int,item[4:7])
        assert x-j==(9 if item[2]=='OR3x1' else 18)
        distances=check((old,new),x,j,y)
        assert distances==tuple(map(int,item[8:10])),(n,distances,item)
        checked[n]=dict(via12=[x,j,y],m2_length_nm=distances)
        for dst,text in zip(fixtures,(body,body2)):
            dst.append('    - '+n+' + USE SIGNAL\n      + ROUTED '+text)
        for primitive_op in new:
            jobs.append('\t'.join(map(str,(n,n,'SIGNAL','replace',*primitive_op))))
    assert count==29430 and set(checked)==set(wanted)
    assert sum(v['m2_length_nm'][0]==0 for v in checked.values())==13
    for dst,name in zip(fixtures,['original','target']):
        (out/(name+'.def')).write_text(''.join(dst)+'END NETS\nEND DESIGN\n')
    (out/'ops.tsv').write_text('\n'.join(jobs)+'\n')
    design=dict(before=digest(e4),after=digest(proposed),ops=digest(out/'ops.tsv'),
                nets=count,changed=checked,operations=len(jobs))
    assert design['after']=='38df63683198b413116a9999fdd17f07ea33a2e1dd7a6f394dd79ad51c45525f'
    (out/'check.json').write_text(json.dumps(design,indent=1)+'\n')
    print('CONFIRMED',count,len(checked),len(jobs))

if __name__=='__main__':
    build(*map(Path,sys.argv[1:]))
