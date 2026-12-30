"""Propose grid routes for the other overloaded two-pin signals in the central SRAM channel."""
from pathlib import Path
import collections
import json
import sys
import resource
import subprocess
import time
import hashlib
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from verify import data, stats, sha
from check_paths import graph
from change import operations


def targets(report):
    raw=json.loads(report.read_text())
    names={}
    for p in raw['pins']:
        k=p['net']
        r=raw['routes'][k]
        if k in names or not r.get('via12_nm') or k=='net30864':
            continue
        if all(90500<=x<=119000 and 88000<=y<=281000 for x,y in r['via12_nm']):
            names[k]=(p,r)
    return names


def get_nets(src,names):
    signals={}
    with src.open('rb') as f:
        for line in f:
            if line.startswith(b'NETS '):
                break
        for line in f:
            if line.startswith(b'END NETS'):
                break
            if not line.startswith(b'    - '):continue
            key=line.split()[1].decode()
            if key in names:
                assert key not in signals
                body=bytearray(line)
                while not body.rstrip().endswith(b';'):
                    body.extend(next(f))
                signals[key]=body.decode()
    assert signals.keys()==names.keys()
    return signals


def geometry(name,body):
    for l,x,y,kind,a,b,c,d in data(body).elements():
        k=int(l[1])
        x,y=map(int,(x,y))
        if kind=='wire':
            u,v=map(int,(a,b))
            yield f'{name} {k} {min(x,u)} {min(y,v)} {max(x,u)} {max(y,v)} - 0\n'
        elif kind=='patch':
            yield f'{name} {k} {x+int(a)} {y+int(b)} {x+int(c)} {y+int(d)} RECT 0\n'
        else:
            assert kind=='via'
            yield f'{name} {k} {x} {y} {x} {y} {a} 0\n'


def create(old,points):
    ends=graph(data(old))
    assert len(points)%2==0 and len(points)>1
    stacked={k for k in (0,len(points)-2) if points[k]==points[k+1]}
    assert len(set(points))+len(stacked)==len(points)
    old_access={(int(x),int(y)):(a,b,c,d) for l,x,y,t,a,b,c,d in data(old).elements()
                if t=='patch' and l=='M2'}
    assert sorted([('M1',x,y) for _,x,y in (points[0],points[-1])])==ends
    assert points[0][0]==points[-1][0]==2
    rows=[old.splitlines()[0]]
    for i,((k,x,y),(l,a,b)) in enumerate(zip(points,points[1:])):
        if i in stacked:
            assert k==2 and (x,y)==(a,b)
            # The original terminal may stack VIA12 and VIA23 at one M2 point.
            # Preserve the landing extension if available. Check new extensions in DRT.
            patch=' '.join(old_access.get((x,y),('-23','-9','0','9')))
            rows.append(f'      NEW M2 ( {x} {y} ) RECT ( {patch} )')
        elif i%2:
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
    proposal='\n'.join(rows)+' ;\n'
    assert graph(data(proposal))==ends
    return proposal


def solve(engine,obstacles,name,start,end,gap,padding):
    (_,x,y),(_,u,v)=start,end
    margin=min(y-87000,282000-v,2200)
    lo,hi=max(min(x,u)-padding,90000),min(max(x,u)+padding,120000)
    cmd=[str(engine),'/dev/stdin',name,*map(str,(*start,*end,margin,gap,lo,hi))]
    run=subprocess.run(cmd,input=obstacles,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    note=dict(parameters=cmd[3:],status=run.returncode,log=run.stderr.decode().strip()[:190])
    assert run.returncode in [0,2,3],note
    return [tuple(map(int,t.split())) for t in run.stdout.splitlines()],note


def pressure():
    with open('/sys/fs/cgroup/memory.stat') as f:
        a={k:int(v) for k,v in (x.split() for x in f)}
    return (a['anon']+a['shmem'])//1048576


def trial(src,report,channel,first,engine,out):
    soft,hard=resource.getrlimit(resource.RLIMIT_AS)
    resource.setrlimit(resource.RLIMIT_AS,(min(480*1048576,hard) if hard!=-1 else 480*1048576,hard))
    names=targets(report)
    assert len(names)==12
    raw=get_nets(src,names)
    for name,(pin,d) in names.items():
        r=data(raw[name])
        assert stats(r)['total_nm']==d['wire_nm']
        assert graph(r)==sorted([('M1',x,y) for x,y in d['via12_nm']])
    static=bytearray()
    active={k:bytearray() for k in names}
    lookup={k.encode():k for k in names}
    with channel.open('rb') as f:
        for line in f:
            key=line.split(b' ',1)[0]
            if key==b'net30864':continue
            if key in lookup:active[lookup[key]].extend(line)
            else:static.extend(line)
    static.extend(''.join(geometry('net30864',first.read_text())).encode())
    assert all(active.values())
    result={}
    for name,(pin,d) in names.items():
        old=raw[name]
        (x,y),(u,v)=sorted(d['via12_nm'],key=lambda t:t[1])
        t=dict(selected=False,attempts=[],original=stats(data(old)),contacts=d['via12_nm'],
               pin=pin['pin'],slew_ps=pin['slew_ps'],old_sha256=hashlib.sha256(old.encode()).hexdigest())
        result[name]=t
        obs=bytes(static)+b''.join(v for n,v in active.items() if n!=name)
        for gap,pad in [(36,4200),(28,5200),(16,5500),(6,6500)]:
            while pressure()>14085:time.sleep(4)
            pts,note=solve(engine,obs,name,(2,x,y),(2,u,v),gap,pad)
            t['attempts'].append(note)
            if not pts:
                if note['status']==2 and gap>=28:continue
                continue
            proposal=create(old,pts)
            z=stats(data(proposal))
            if z['total_nm']>=d['wire_nm'] or z['via_count']>=d['vias']:
                note['rejected']=z
                continue
            active[name]=''.join(geometry(name,proposal)).encode()
            (out/(name+'.route')).write_text(proposal)
            (out/(name+'.path')).write_text(''.join(' '.join(map(str,k))+'\n' for k in pts))
            t.update(selected=True,proposal=z,sha256=sha(out/(name+'.route')))
            break
        print(name,d['wire_nm'],t.get('proposal',{}).get('total_nm'),d['vias'],t.get('proposal',{}).get('via_count'),[n['status'] for n in t['attempts']],flush=True)
        (out/'partial.json').write_text(json.dumps(result,indent=2)+'\n')
    selected=[k for k,t in result.items() if t['selected']]
    assert selected
    ops=''.join(s for k in selected for s in operations((out/(k+'.route')).read_text()))
    (out/'ops.tsv').write_text(ops)
    res=dict(approved=False,scope='Proposals on top of Short2. Endpoint, tree and grid checks only. New locations must be checked with OpenROAD and re-extracted.',
             selected=selected,nets=result,files={f.name:sha(f) for f in [src,report,channel,first,engine,out/'ops.tsv']})
    (out/'plan.json').write_text(json.dumps(res,indent=2)+'\n')


if __name__=='__main__':
    trial(*map(Path,sys.argv[1:]))
