"""Assert the local changes in the actual GDS and DEF, including the via stacks."""
from collections import Counter
from pathlib import Path
import json
import sys
from center import sites, netpath, via, defpath, defvia

if not __debug__:
    raise RuntimeError('Use assertions')

where = Path(__file__).resolve().parent / 'measured/local'


def read(name):
    return json.loads((where / name).read_text())


def boxes(shapes, layer, name='rectangles'):
    return {tuple(r) for r in shapes[layer][name]}


def rect(a,b,c,d):
    return tuple(k*4 for k in (a,b,c,d))


def encloses(a,b):
    return a[0]<=b[0] and a[1]<=b[1] and a[2]>=b[2] and a[3]>=b[3]


def stack(section,x,y,u,net,dx):
    # The full 18x18 nm V1 cut lies on both M1 and M2.
    # The other end of the local M2 line must still terminate on the same M3 net.
    first = rect(x-9,y-9,x+9,y+9)
    end = rect(u-9,y-9,u+9,y+9)
    assert first in boxes(section,'V1') and end in boxes(section,'V2')
    assert any(encloses(q,first) for q in boxes(section,'M1')) or dx == 0
    low,high=sorted((x,u))
    span = rect(low-9,y-9,high+9,y+9)
    assert span+(net,) in boxes(section,'M2','named')
    assert rect(low-14,y-9,high+14,y+9) in boxes(section,'M2')
    assert any(encloses(b,end) and b[-1]==net for b in boxes(section,'M3','named'))
    assert any(encloses(b,end) for b in boxes(section,'M3'))
    if dx:
        # Source and drain contacts on the same two OR3x1 output arms.
        sign=1 if net=='_04191_' else -1
        tap=rect(x-9,y+15*sign-9,x+9,y+15*sign+9)
        assert tap in boxes(section,'V0')
        assert any(encloses(q,tap) and encloses(q,first) for q in boxes(section,'M1'))


def verify():
    cases = ['base','e4','centered']
    reports = [read(k+'.json') for k in cases]
    g = [read(k+'.metal.json') for k in cases]
    data = {}
    for name,r,s in zip(cases,reports,g):
        assert r['sha256']==s['gds_sha256'] and len(r['windows'])==len(s['windows'])==3
        assert r['halo_nm']==2000 and not r['latchup'] and not r['global_drc']
        for w,v in zip(r['windows'],reports[0]['windows']):
            assert w['core_nm']==v['core_nm'] and len(w['rules'])==265 and w['rules']==v['rules']
        for tool in ['crop','check','metal']:
            log = (where/(tool+'-'+name+'.log')).read_text()
            assert 'finished 0 peak' in log and 'stopping only this trial' not in log
        rows = [m for w in r['windows'] for m in w['markers']]
        data[name]=dict(total=len(rows),wires=sum(m[1]=='wires' for m in rows),
                        categories=dict(Counter(m[0] for m in rows)))
    def markers(r):
        return Counter(json.dumps(m) for w in r['windows'] for m in w['markers'])
    a,b,c=map(markers,reports)
    assert a==b and a.total()==23 and not c-b and c.total()==21
    removed=[json.loads(k) for k in (b-c).elements()]
    assert all(m[:2]==['M1.S.2','wires'] for m in removed)
    assert data['centered']['wires']==0
    for i in [0,2]:
        assert g[1]['windows'][i]==g[2]['windows'][i]
    old,new = [z['windows'][1] for z in g[1:]]
    assert old.keys()==new.keys()
    assert all(old[k]==new[k] for k in ['M3','V2','V0'])
    expect = {k:set() for k in ['m1','v1','v1new','m2','m2new','lines','linesnew']}
    for cell,net,x,y,u in sites:
        sign=1 if cell=='_13175_' else -1
        for dx in (0,-9):
            stack(old if dx==0 else new,x+dx,y,u,net,dx)
            l,r=sorted((x+dx,u))
            suffix='new' if dx else ''
            expect['v1'+suffix].add(rect(x+dx-9,y-9,x+dx+9,y+9))
            expect['m2'+suffix].add(rect(l-14,y-9,r+14,y+9))
            expect['lines'+suffix].add(rect(l-9,y-9,r+9,y+9)+(net,))
        expect['m1'].add(rect(x,y-11,x+9,y+11))
    for layer,kind,mode in [('M1','m1','rectangles'),('V1','v1','rectangles'),
                            ('M2','m2','rectangles'),('M2','lines','named')]:
        x,y = boxes(old,layer,mode),boxes(new,layer,mode)
        assert x-y==expect[kind] and y-x==expect.get(kind+'new',set())
    for fmt in ['gds','def']:
        f=read('6_final.'+fmt+'.json')
        assert f['before']==read('../physical.json')[fmt+'_sha256']
        def commands(x,y,u,net):
            return [via(x,y),netpath(net,x,y,u)] if fmt=='gds' else [defvia(x,y),defpath(x,y,u)]
        edits={(a.hex(),b.hex()) for _,net,x,y,u in sites for a,b in zip(commands(x,y,u,net),commands(x-9,y,u,net))}
        assert {(a,b) for _,a,b in f['changes']}==edits and len(f['changes'])==4
        if fmt=='gds':
            local=read('centered.gds.json')
            assert local['before']==reports[1]['sha256'] and local['after']==reports[2]['sha256']
            assert {(a,b) for _,a,b in local['changes']}==edits
    payload = dict(variants=data,removed=removed,window_rules=265,windows=3,halo_nm=2000,global_drc=False,
                   approved=False,final_timing=False,whole_layout_connectivity_after_shift=False)
    print('Verified',data)
    return payload


if __name__=='__main__':
    path=Path(sys.argv[1])
    path.write_text(json.dumps(verify(),indent=2)+'\n')
