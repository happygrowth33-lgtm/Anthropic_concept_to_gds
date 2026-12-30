"""Compare the full HBM footprint plus 2 micrometres on every side with the standalone references."""
from collections import Counter
from pathlib import Path
from decimal import Decimal
import re,sys,json,hashlib
if not __debug__:raise RuntimeError()
def canonical(row,dx):
    name,origin,(l,b,r,t),geometry=row
    def shift(m):
        x,y=Decimal(m[1])*4000,Decimal(m[2])*4000
        assert x==int(x) and y==int(y)
        return f'{int(x)-dx},{int(y)}'
    text,n=re.subn(r'(-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?),(-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)',shift,geometry)
    assert n==geometry.count(',') and n>=2
    return name,(l-dx,b,r-dx,t),text
def run(out,merged,child,parent):
    sources={}
    data={}
    for key,d in [('merged',merged),('child',child),('parent',parent)]:
        a=json.loads((d/'checks.json').read_text())
        assert a['tag']==key and a['halo_nm']==2000 and len(a['rules'])==265
        assert a['dbu_nm']==.25 and not a['full_drc'] and not a['latchup']
        assert a['offset_dbu']==(0 if key=='child' else 20736)
        assert [k for k,h in a['order']]==[f'{i}-{j}.json' for i in range(9) for j in range(3)]
        rows=Counter()
        for f,h in a['order']:
            blob=(d/f).read_bytes()
            assert hashlib.sha256(blob).hexdigest()==h
            w=json.loads(blob)
            i,j=map(int,f[:-5].split('-'))
            x=a['offset_dbu']-8000;y=-8000
            assert w['bbox']==[x+990592*i//9,y+275200*j//3,x+990592*(i+1)//9,y+275200*(j+1)//3]
            rows.update(canonical(r,a['offset_dbu']) for r in w['markers'])
        sources[key]=a
        data[key]=rows
    for a in sources.values():
        assert a['code']==sources['merged']['code'] and a['rules']==sources['merged']['rules']
    m=data['merged'];base=data['child']|data['parent']
    def by_rule(items):
        c=Counter()
        for key,n in items.items():c[key[0]]+=n
        return c
    added=m-base;removed=base-m
    result=dict(input_sha256={k:a['input_sha256'] for k,a in sources.items()},
                scope='HBM insert before spine, macros included, footprint plus 2 um, 2 um rule halo',windows_each=27,
                markers={k:sum(v.values()) for k,v in data.items()},by_rule={k:by_rule(v) for k,v in data.items()},
                added=added.total(),removed=removed.total(),new_by_rule=by_rule(added),removed_by_rule=by_rule(removed),
                examples=added.most_common(6),code=sources['merged']['code'],rules=265,full_drc=False,latchup=False,approved=False)
    print('DIFFERENCE',result['markers'],'added',result['added'],'removed',result['removed'],result['new_by_rule'])
    out.write_text(json.dumps(result,indent=2)+'\n')
if __name__=='__main__':run(*map(Path,sys.argv[1:]))
