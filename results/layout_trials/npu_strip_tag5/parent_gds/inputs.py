"""Check trial interfaces and transfer only clock wires produced by the OpenROAD fixture."""
from collections import Counter
from decimal import Decimal
from pathlib import Path
import hashlib
import json
import re
import sys

ORIGINAL='8fa4829e387124260338eb691b59dd61f2f3283e462dc7840f449d018b118d45'


def sha(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()


def nm(text):
    value=Decimal(text)*1000
    assert value==int(value)
    return int(value)


def names(s):return s.replace('\\[','[').replace('\\]',']')


def dimensions(path):
    with path.open() as src:
        for line in src:
            t=line.split()
            if t[:1]==['SIZE']:return nm(t[1]),nm(t[3])
    raise ValueError(path)


def lef(path):
    with path.open() as src:
        pin=layer=direction=kind=None
        for line in src:
            t=line.split()
            if not t:continue
            if t[0]=='OBS':break
            if t[0]=='PIN':pin=names(t[1]);layer=direction=kind=None
            if t[0]=='LAYER':layer=t[1]
            if t[0]=='USE':kind=t[1]
            if t[0]=='DIRECTION':direction=t[1]
            if t[0]=='RECT':
                assert pin and kind and direction and len(t)==6 and layer in ['M4','M5','M6','M7']
                assert (pin in ('VDD','VSS'))==(kind in ('POWER','GROUND'))
                yield pin,direction,kind,layer,tuple(nm(v) for v in t[1:5])
            if t[0] in ['POLYGON','PATH','VIA']:raise ValueError(t)


def compare(old,refs):
    rows={}
    for a in sorted(old.glob('*.lef')):
        b=refs/a.name
        assert dimensions(a)==dimensions(b)
        changed=sha(a)!=sha(b)
        if changed:
            assert a.stem in ['npu_spine','npu_hbm_end']
            counts=Counter(lef(a))
            for shape in lef(b):
                assert counts[shape]>0,(a.stem,shape)
                counts[shape]-=1
            assert not +counts
            del counts
        c=Counter(p if p in ('VDD','VSS') else 'signal' for p,*_ in lef(b))
        rows[a.stem]=dict(shapes=c,before=sha(a),selected=sha(b),differences=0,size_nm=dimensions(a))
    assert len(rows)==7
    assert sum(sum(rows[t]['shapes'].values()) for t in ('npu_spine','npu_hbm_end'))==10194
    return rows


def nets(path):
    with path.open() as f:
        for line in f:
            if line.startswith('NETS '):break
        for line in f:
            if line.startswith('END NETS'):return
            assert line.startswith('    - '),line
            body=line
            while not body.endswith(';\n'):body+=next(f)
            yield names(line.split()[1]),body
    raise ValueError('NETS incomplete')


def transfer(source,before,after,target):
    assert sha(source)==ORIGINAL
    a,b=dict(nets(before)),dict(nets(after))
    assert set(a)==set(b)=={'ck_t[0]','ck_t[1]'}
    for k in a:
        assert a[k].splitlines()[0]==b[k].splitlines()[0]
        assert b[k].count('sg_bar')==2 and b[k].count('VIA45')==2
        assert a[k].count('sg_bar')==0 and a[k].count('VIA45')==1
        assert a[k].splitlines()[2].removesuffix(' ;')==b[k].splitlines()[2]
    cnt=0
    with source.open() as f,target.open('w') as g:
        for line in f:
            g.write(line)
            if line.startswith('NETS '):break
        for key,body in nets(source):
            if key in a:
                assert body==a[key]
                body=b[key]
            cnt+=1
            g.write(body)
        g.write('END NETS\nEND DESIGN\n')
    assert cnt==78988
    # Reconstructing the original from the complete delivered DEF must reproduce every byte.
    rev=hashlib.sha256()
    with target.open() as f:
        for line in f:
            rev.update(line.encode())
            if line.startswith('NETS '):break
        n=0
        for key,body in nets(target):
            if key in b:
                assert body==b[key]
                n+=1
            rev.update(a.get(key,body).encode())
        rev.update(b'END NETS\nEND DESIGN\n')
    assert rev.hexdigest()==ORIGINAL and n==2
    return dict(before=ORIGINAL,after=sha(target),nets=cnt,changed=sorted(b),unaltered=cnt-2,
                reversed_sha256=rev.hexdigest(),original_clock_sha256=sha(before),corrected_clock_sha256=sha(after))


if __name__=='__main__':
    if not __debug__:raise ValueError('enable assertions')
    root=Path(sys.argv[1])
    models=compare(root/'old/lef',root/'refs')
    checks=transfer(root/'old/routing/npu_strip_tag5_trial.def',root/'rawclk/clocks.def',root/'fixclk/clocks.def',
                    root/'build/npu_strip.def')
    checks['interfaces']=models
    (root/'build/inputs.json').write_text(json.dumps(checks,indent=2)+'\n')
    print('CLOCK_DEF',checks['after'],checks['unaltered'],'unchanged')
    for k,v in models.items():print(k,v['shapes'])
