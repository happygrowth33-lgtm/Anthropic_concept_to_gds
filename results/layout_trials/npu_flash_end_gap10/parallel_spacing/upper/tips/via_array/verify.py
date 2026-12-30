"""Reconcile the three window runs, two full stream rewrites and metal samples."""
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
import sys

from change import edits
import center
from corner import extra

if not __debug__:
    raise RuntimeError('Use assertions')
root=Path(__file__).resolve().parent
data=root/'measured'


def read(k):
    return json.loads((data/k).read_text())


def verify_edits(routes):
    delta=json.loads((root/'delta.json').read_text())
    for fmt in ['def','gds']:
        first=read('all-'+fmt+'.json')
        last=read('joint-'+fmt+'.json')
        assert first['before']==read('physical.json')[fmt+'_sha256']
        assert first['after']==last['before']
        assert last['after']==delta[fmt]['result']
        assert delta[fmt]['base']==read('original.json')[fmt]
        expected=Counter((name,a.hex(),b.hex()) for name,site in routes.items() for a,b in edits(name,site,fmt))
        change=Counter((n,a,b) for i,n,a,b in first['changes'])
        assert change==expected and len(change)==91
        _,net,x,y,u=extra
        def pair(x):
            if fmt=='gds':
                return (center.via(x,y),center.netpath(net,x,y,u))
            return (center.defvia(x,y),center.defpath(x,y,u))
        second=Counter((a.hex(),b.hex()) for a,b in zip(pair(x),pair(x-18)))
        assert Counter((a,b) for i,a,b in last['changes'])==second
        if fmt=='gds':
            part1,part2=read('all.gds.edits.json'),read('joint.gds.edits.json')
            assert expected==Counter((n,a,b) for _,n,a,b in part1['changes'])
            assert second==Counter((a,b) for i,a,b in part2['changes'])
            assert part2['after']==read('joint.json')['sha256']
            assert part1['after']==read('all.json')['sha256']==part2['before']
            assert part1['before']==read('base.json')['sha256']
        for stage in [first,last]:
            pos=0
            for row in stage['changes']:
                assert row[0]>=pos
                pos=row[0]+len(bytes.fromhex(row[-2]))


def rectangle(a,b,c,d):
    return [4*v for v in (a,b,c,d)]


def covered(rect,runs):
    # Cover the exact contact rectangle, allowing a union of abutting polygons.
    l,b,r,t=rect
    slices=sorted({l,r} | {v for a,y,c,z in runs for v in (a,c) if l<v<r})
    for x0,x1 in zip(slices,slices[1:]):
        floor=b
        for a,z in sorted((y,v) for x,y,u,v in runs if x<=x0 and u>=x1):
            if a<=floor:
                floor=max(z,floor)
        if floor<t:
            return False
    return True


def verify_shapes(routes):
    before=read('base.shapes.json')
    after=read('joint.shapes.json')
    assert before['sha256']==read('base.json')['sha256']
    assert after['sha256']==read('joint.json')['sha256']
    driver,label,x,y,u=extra
    sites=dict(routes)
    sites[label]=dict(instance=driver,center_nm=[x,y],opposite_nm=u,orient='FS',stacked=False)
    assert len(sites)==53 and before['samples'].keys()==after['samples'].keys()==sites.keys()
    rows=[]
    for name,r in sorted(sites.items()):
        a,b=before['samples'][name],after['samples'][name]
        x,y=r['center_nm']
        offset=18 if name==label else 9
        tx=x-offset
        u=r['opposite_nm']
        old=rectangle(x-9,y-9,x+9,y+9)
        new=rectangle(tx-9,y-9,tx+9,y+9)
        assert old in a['V1'] and new in b['V1'] and old not in b['V1']
        assert covered(new,b['M1']) and covered(new,b['M2']),name
        assert covered(new,b['named']),name
        assert covered(rectangle(min(tx,u)-9,y-9,max(tx,u)+9,y+9),b['M2']),name
        assert a['V2']==b['V2']
        if r['stacked']:
            assert old in b['V2'] and covered(old,b['M2'])
        rows.append([name,r['instance'],'OAI21x1' if name==label else 'OR3x1',r['orient'],x,tx,y,
                     ('비아 사이 연결' if r['stacked'] else '배선 끝 이동'),abs(u-x),abs(u-tx),
                     ('M1.S.6' if name==label else 'M1.S.2'),0])
    return rows


def connection():
    actual,prior=read('connect.json'),read('e4-connect.json')
    assert actual['layout']=='29dfae2e076c7240' and prior['layout']=='9561d0e43185faa8'
    assert actual['clean'] and not actual['faults']
    assert actual['instances']==358802 and actual['pins']==786781 and actual['nets']==29585
    assert actual['wires']==prior['wires']+13==358142
    for key in ('ports','macros','instances','pins','nets','pieces_vdd','pieces_vss','crumbs_at',
                'vias_without_metal','wires_with_another_name','of_them_without_a_wire'):
        assert actual[key]==prior[key]
    assert actual['crumbs']==1 and actual['longest_crumb_um']==0.028
    raw=(data/'connect.log').read_text()
    assert 'finished 0 peak' in raw
    assert json.loads(next(ln for ln in raw.splitlines() if ln.startswith('{"top"')))==actual
    for test in ('check-base','check-all','check-joint','layers-base','layers-joint'):
        log=(data/(test+'.log')).read_text()
        assert 'finished 0 peak' in log and 'stopping only this trial' not in log
    return dict(layout=actual['layout'],contacts=53,gates=195,or3=52,adjacent=1,stacked=13,
                windows=52,window_side_nm=270,rules=265,halo_nm=2000,markers=[53,1,0],
                full_gds_connectivity=True,approved=False,full_drc=False,timing_after_moves=False,ir=False)


def report(dst):
    (dst/'summary.json').write_text(json.dumps(connection(),indent=2)+'\n')
    routes=read('routes.json')
    assert len(routes)==52 and sum(s['stacked'] for s in routes.values())==13
    verify_edits(routes)
    rows=verify_shapes(routes)
    trials=[read(k+'.json') for k in ('base','all','joint')]
    assert all(len(t['rules'])==265 and t['rules']==trials[0]['rules'] and t['halo_nm']==2000 for t in trials)
    assert all(t['sites'].keys()==routes.keys() for t in trials)
    for k,s in routes.items():
        x,y=s['center_nm']
        a,b,c=(t['sites'][k] for t in trials)
        assert a['core_nm']==b['core_nm']==c['core_nm']==[x-135,y-135,x+135,y+135]
        assert a['instance']==b['instance']==c['instance']==s['instance']
        assert all(m[1]=='wires' for m in a['markers'])
        assert sum(m[0]=='M1.S.2' for m in a['markers'])==1
        assert b['markers']==[m for m in a['markers'] if m[0]!='M1.S.2']
        assert not c['markers']
    assert [t['totals'] for t in trials]==[{'M1.S.2':52,'M1.S.6':1},{'M1.S.6':1},{}]
    with (dst/'locations.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f)
        w.writerow(['신호망','구동기','셀','방향','이전 x(nm)','변경 x(nm)','y(nm)','모양','기존 구간(nm)',
                    '변경 구간(nm)','해소한 규칙','남은 국부 표식'])
        w.writerows(rows)
    print('Checked 53 contact shapes across 52 sites, 265 window rules and 93 disjoint edits in each full artifact.')
    return rows


if __name__=='__main__':
    out=Path(sys.argv[1])
    out.mkdir(exist_ok=True,parents=True)
    report(out)
