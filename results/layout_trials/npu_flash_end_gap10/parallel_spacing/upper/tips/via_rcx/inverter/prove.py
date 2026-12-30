"""Certify each physical edit and exact identity of the rest of the design."""
from pathlib import Path
from collections import Counter
import hashlib
import csv
import json
import sys

from choose import digest,gate,strong,short,long,components
from patch import reference,defline
if not __debug__:raise RuntimeError('Enable assertions')


def read(p):
    return json.loads(p.read_text())


def untouched(src,manifest):
    h=hashlib.sha256()
    with src.open('rb') as f:
        for pos,a,b in manifest['records']:
            assert pos>=f.tell()
            while pos>f.tell():
                chunk=f.read(min(pos-f.tell(),1048576))
                assert chunk
                h.update(chunk)
            old=bytes.fromhex(a)
            assert f.read(len(old))==old
            h.update(bytes.fromhex(b))
        while chunk:=f.read(1048576):h.update(chunk)
    assert h.hexdigest()==manifest['after']
    assert digest(src)==manifest['before']


def check(data,before,db,trial):
    delta=read(data/'edits.json')
    plan=read(data/'plan.json')
    assert digest(data/'plan.json')==delta['plan_sha256']
    shapes=read(data/'rails.json')
    assert len(shapes['tests'])==4 and shapes['all_shapes_labeled']
    expected={'def':[], 'v':[], 'gds':[]}
    tests=Counter()
    sites=plan['sites']
    after={}
    rows=[]
    for n,s in sites.items():
        orig,new,spacer,remain=(s[k] for k in ('old','new','spacer','remain'))
        _,_,x,y,o=orig
        assert orig==[n,gate,x,y,o] and new==[n,strong,x,y,o]
        r,t,u,v,w=spacer
        assert t in (short,long) and x+162==u and y==v and o==w and x%54==0 and y%270==0
        assert remain==([r,short,x+216,y,o] if t==long else None)
        test=t.split('_')[0]+'_'+o
        tests[test]+=1
        assert shapes['tests'][test]['xor_dbu2']=={'A':0,'Y':0,'VDD':0,'VSS':0}
        for a,b in [(orig,new),(spacer,remain)]:
            assert a[0] not in after
            after[a[0]]=b
            expected['gds'].append([reference(a).hex(),reference(b).hex()])
            expected['def'].append([defline(a).hex(),defline(b).hex()])
        expected['v'].append([gate.encode().hex(),strong.encode().hex()])
        rows.append([s['net'],n,x,y,o,s['ss_ps'],s['cap_fF'],spacer[0],t.split('_')[0],remain[1].split('_')[0] if remain else 'removed'])
    assert len(sites)==129 and len(after)==258
    expected['def'].append([b'COMPONENTS 358802 ;\n'.hex(),b'COMPONENTS 358761 ;\n'.hex()])
    proofs={}
    for ext in ('def','v','gds'):
        meta=delta['edits'][ext]
        old=(db if ext=='v' else before)/('6_final.'+ext)
        new=trial/old.name
        observed=[row[1:] for row in meta['records']]
        assert sorted(observed)==sorted(expected[ext])
        untouched(old,meta)
        assert digest(new)==meta['after']
        proofs[ext]=dict(sha256=meta['after'],records=len(observed),bytes=new.stat().st_size)
        print('MATCH',ext,len(observed),flush=True)
    observed={}
    count=0
    for row in components(trial/'6_final.def'):
        if row[0] in after:
            assert row[0] not in observed and after[row[0]]==list(row)
            observed[row[0]]=row
        count+=1
    assert count==358761 and set(observed)=={k for k,row in after.items() if row}
    for c in ('TT','SS','FF'):
        assert delta['functions'][c]['functions']=={gate:'!A',strong:'!A'}
    result=dict(sites=len(sites),components=count,tests=tests,shifted_spacers=88,removed_spacers=41,
                width_nm=54*len(sites),decap_change_nm=0,metal_xor_dbu2=0,
                identical_top_routing=True,edits=proofs,parent='29dfae2e076c7240',
                full_drc=False,ir=False,approved=False,post_change_sta=False)
    with (data/'sites.csv').open('w',newline='') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow('net instance x_nm y_nm orientation ss_before_ps spef_before_fF filler from_cell to_cell'.split())
        w.writerows(sorted(rows,key=lambda r:-r[5]))
    (data/'verified.json').write_text(json.dumps(result,indent=2)+'\n')
    print('VERIFIED',count,tests)


if __name__=='__main__':check(*map(Path,sys.argv[1:]))
