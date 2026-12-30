"""Compare all I126 and AND20 nets and translate only the 20 changed routes into OpenDB operations."""
import json,sys
from pathlib import Path
if not __debug__:raise RuntimeError("assertions required")
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parents[3]))
from routes import check,routes,nets,digest

def build(e4,proposed,out):
    wanted=json.loads((here/'measured/sites.json').read_text())
    assert len(wanted)==20 and sum(r['stacked'] for r in wanted.values())==8
    with e4.open() as f:
        header=[next(f) for _ in range(6)]+['COMPONENTS 0 ;\nEND COMPONENTS\nNETS 20 ;\n']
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
        assert n not in checked and '( '+item['instance']+' Y )' in a
        h,body,old=routes(a)
        h2,body2,new=routes(b)
        assert h==h2
        x,y=item['center_nm']
        j=x-9
        assert not item['stacked'] or item['opposite_nm']==x
        distances=check((old,new),x,j,y)
        end=item['opposite_nm']
        assert distances==(abs(end-x),abs(end-j)),(n,distances,item)
        assert item['stacked']==(distances[0]==0)
        assert len(new)==len(old)+int(item['stacked'])
        checked[n]=dict(via12=[x,j,y],m2_length_nm=distances)
        for dst,text in zip(fixtures,(body,body2)):
            dst.append('    - '+n+' + USE SIGNAL\n      + ROUTED '+text)
        for primitive_op in new:
            jobs.append('\t'.join(map(str,(n,n,'SIGNAL','replace',*primitive_op))))
    assert count==29430 and set(checked)==set(wanted)
    assert sum(v['m2_length_nm'][0]==0 for v in checked.values())==8
    for dst,name in zip(fixtures,['original','target']):
        (out/(name+'.def')).write_text(''.join(dst)+'END NETS\nEND DESIGN\n')
    (out/'ops.tsv').write_text('\n'.join(jobs)+'\n')
    design=dict(before=digest(e4),after=digest(proposed),ops=digest(out/'ops.tsv'),
                nets=count,changed=checked,operations=len(jobs))
    assert design['before']=='c7a8f95ea45ddf9c464512c1fbdd209557629cebcdb4ff8dcf131967d7b2cd35'
    assert design['after']=='6e61a1e261817aae04e7054e8b684a9aa796e96fb7772fe055288ac3d8625165'
    (out/'check.json').write_text(json.dumps(design,indent=1)+'\n')
    print('CONFIRMED',count,len(checked),len(jobs))

if __name__=='__main__':
    build(*map(Path,sys.argv[1:]))
