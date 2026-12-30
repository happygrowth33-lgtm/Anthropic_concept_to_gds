"""Build and validate a single-net replacement for the worst TT slew pin."""
from pathlib import Path
import hashlib, json, sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from change import operations
from verify import data, stats, sha
from check_paths import graph


def route(path):
    digest=hashlib.sha256()
    body=None
    with path.open('rb') as f:
        for line in f:
            if line.startswith(b'    - net30864 '):
                assert body is None
                body=bytearray(line)
                while not body.rstrip().endswith(b';'):
                    body.extend(next(f))
            else:
                digest.update(line)
    assert body.startswith(b'    - net30864 ( wire30865 A ) ( wire30866 Y ) + USE SIGNAL\n')
    return body.decode(),digest.hexdigest()


def prepare(src,points,w):
    body, stamp=route(src/'changed.def')
    old=data(body)
    ends=graph(old)
    assert ends==[('M1',102141,92655),('M1',103725,277335)]
    path=[tuple(map(int,s.split())) for s in points.read_text().splitlines()]
    assert path[0]==(2,102141,92655) and path[-1]==(2,103725,277335)
    assert len(path)==len(set(path))
    rows=[body.splitlines()[0]]
    for i,((k,x,y),(l,a,b)) in enumerate(zip(path,path[1:])):
        if i%2:
            assert abs(k-l)==1 and (x,y)==(a,b)
            m=min(k,l)
            rows.append(f'      NEW M{m} ( {x} {y} ) VIA{m}{m+1}')
        else:
            assert k==l and (x==a)!=(y==b) and 2<=k<=7 and (k%2==1)==(x==a)
            at=x if k%2 else y
            if k==2:
                assert 45<=at%270<=225 and (at%270-45)%36==0
            else:
                pitch=36 if k==3 else 48 if k<6 else 64
                assert at%pitch==pitch//4
            tail=f'* {max(y,b)}' if k%2 else f'{max(x,a)} *'
            rows.append(f'      NEW M{k} ( {min(x,a)} {min(y,b)} ) ( {tail} )')
    for _,x,y in ends:
        rows.append(f'      NEW M1 ( {x} {y} ) VIA12')
    rows[1]=rows[1].replace('NEW','+ ROUTED')
    proposed='\n'.join(rows)+' ;\n'
    new=data(proposed)
    assert graph(new)==ends
    original,trial=stats(old),stats(new)
    assert original['total_nm']==437470 and original['via_count']==212 and trial['total_nm']<205000
    assert all(98000<x<105000 and 91000<y<279000 for k,x,y in path)
    (w/'net30864.route').write_text(proposed)
    (w/'ops.tsv').write_text(''.join(operations(proposed)))
    plan=dict(net='net30864',approved=False, before=original,proposal=trial,unchanged_hash=stamp,
              from_def=sha(src/'changed.def'), operations=sha(w/'ops.tsv'),points=sha(points),terminals=ends,
              saved_nm=original['total_nm']-trial['total_nm'],saved_vias=original['via_count']-trial['via_count'],
              scope='Grid proposal. Both VIA12 terminals connected by one tree. No electrical or DRC credit.')
    (w/'plan.json').write_text(json.dumps(plan,indent=2)+'\n')
    print('PROPOSAL',trial['total_nm'],trial['via_count'],plan['saved_nm'],plan['saved_vias'])


def verify(src,w,target):
    plan=json.loads((w/'plan.json').read_text())
    new,stamp=route(w/'changed.def')
    assert plan['from_def']==sha(src/'changed.def')
    assert plan['unchanged_hash']==stamp
    assert sha(src/'changed.v')==sha(w/'changed.v')
    items=data(new)
    assert items==data((w/'net30864.route').read_text())
    assert [list(x) for x in graph(items)]==plan['terminals']
    plan.update(trial_odb=sha(w/'changed.odb'),trial_def=sha(w/'changed.def'),netlist=sha(w/'changed.v'),
                scope='Isolated pre-fill ODB. DEF bytes outside net30864 and the original netlist match. Marker counts and timing are separate.')
    target.write_text(json.dumps(plan,indent=2)+'\n')
    print('VERIFIED',plan['net'],plan['saved_nm'],plan['saved_vias'])


if __name__=='__main__':
    action,*args=sys.argv[1:]
    {'prepare':prepare,'verify':verify}[action](*map(Path,args))
