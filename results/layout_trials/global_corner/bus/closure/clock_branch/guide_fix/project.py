"""Materialize missing middle routing cells when two vias meet at a pin."""
from collections import Counter,defaultdict
from pathlib import Path
import hashlib,csv,gzip,json,sys,re

here=Path(__file__).resolve().parent
def footprint(rec):
    layer,via,term,congested,x,y,u,v=rec
    assert not congested and x%570==y%570==u%570==0 and (v%570==0 or v==139968)
    assert x<u and y<v
    tiles={(i,j) for i in range(x//570,(u-1)//570+1) for j in range(y//570,min(244,(v-1)//570)+1)}
    assert tiles and (layer==via or len(tiles)==1)
    return tiles
def linked(points,first_layer_lateral=False):
    seen=set()
    stack=[next(iter(points))]
    while stack:
        p=stack.pop()
        if p in seen:continue
        seen.add(p)
        i,j,l=p
        near={(i,j,l-1),(i,j,l+1)}
        if l>1 or first_layer_lateral:
            near.update([(i+1,j,l),(i-1,j,l),(i,j+1,l),(i,j-1,l)])
        stack.extend((near&points)-seen)
    return seen==points

def build(src):
    inputs=src/'merged.tsv'
    runtime=src/'detail.log'
    msg=runtime.read_text()
    assert 'VERIFIED_LEAVES 64980 2 4' in msg and 'finished 2 peak' in msg
    assert 'GCELLGRID Y 0 DO 245 STEP 570' in msg
    names=re.findall(r'^\[ERROR DRT-0218\] Guide is not connected to design for net (\S+)$',msg,re.M)
    errors=set(names)
    assert len(names)==len(errors)==424
    groups=defaultdict(list)
    for line in inputs.read_text().splitlines()[1:]:
        name,*values=line.split('\t')
        groups[name].append(tuple(int(v.removeprefix('M')) for v in values))
    assert len(groups)==987 and errors<=set(groups)
    taps=sum(r[2] for rows in groups.values() for r in rows)
    records=sum(map(len,groups.values()))
    assert taps==1995 and records==12550
    classified=Counter()
    patches=[]
    for name,rows in sorted(groups.items()):
        main=set()
        projected=defaultdict(list)
        for row in rows:
            layer,via,term,_,*rect=row
            for i,j in footprint(row):
                main.add((i,j,layer))
                if layer!=via:
                    assert abs(layer-via)==1
                    projected[i,j,via].append((layer,term,tuple(rect)))
        absent=set(projected)-main
        assert linked(main|set(projected))
        assert linked(main)==(not absent)
        if not absent:
            assert name not in errors
            continue
        (tile,)=absent
        a,b=sorted(projected[tile])
        k=tile[2]
        assert k in (2,6) and (a[0],b[0])==(k-1,k+1)
        assert a[1]+b[1]==1 and a[2]==b[2]
        flag=name in errors
        classified[(flag,k,linked(main,True))]+=1
        patches.append((name,'M'+str(k),*a[2],int(flag)))
        assert linked(main|{tile}) and main|set(projected)==main|{tile}
    assert len(patches)==431 and sum(r[-1] for r in patches)==len(errors)
    counts=Counter(r[1] for r in patches)
    assert counts=={'M2':428,'M6':3}
    assert sum(v for (failed,_,touch),v in classified.items() if failed and touch)==13
    with (here/'add.tsv').open('w') as f:
        w=csv.writer(f,delimiter='\t',lineterminator='\n')
        w.writerow('net metal x1 y1 x2 y2 DRT0218'.split())
        w.writerows(patches)
    for path in (inputs,runtime):
        (here/(path.name+'.gz')).write_bytes(gzip.compress(path.read_bytes(),mtime=0))
    digest=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
    record=dict(inputs={p.name:digest(p) for p in [inputs,runtime,here/'add.tsv']},errors=len(errors),additional=len(patches)-len(errors),
                nets=len(groups),terminal_guides=taps,old=records,added=len(patches),new=records+len(patches),
                layer=counts,missing_after=0,connected_primary_after=len(groups),m1_touching_failures=13,
                scope='One additional guide per missing landing within existing via projections. Static guide graph only. Actual routing still required.')
    (here/'summary.json').write_text(json.dumps(record,indent=2)+'\n')
    print('GUIDES',classified,records,len(patches),counts,records+len(patches))
if __name__=='__main__':build(Path(sys.argv[1]))
