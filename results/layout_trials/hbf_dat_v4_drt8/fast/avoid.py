"""Move conflicting runs or vias away from the markers reported by local DRT."""
from collections import defaultdict
from decimal import Decimal
from pathlib import Path
import json,re,sys,time
from cluster import geometry,create,solve,pressure,data,stats,operations,sha
from verify import marks


def nearest(rec,path):
    m=re.search(r'\(([\d.]+), ([\d.]+)\) - \(([\d.]+), ([\d.]+)\) on Layer ([VM])(\d+)',rec[2])
    assert m
    x,y,u,v=[int(Decimal(m[i])*1000) for i in range(1,5)]
    k=int(m[6])
    levels=[k+1] if m[5]=='V' else [k]
    choices=[]
    for i,(l,a,b) in enumerate(path):
        if l not in levels:continue
        if m[5]=='V' and not any((k,a,b)==n for n in path[max(i-1,0):i+2]):continue
        dx,dy=max(0,x-a,a-u),max(0,y-b,b-v)
        choices.append((dx*dx+dy*dy,l,a,b))
    if choices and min(choices)[0]<100**2:
        _,l,a,b=min(choices)
        assert l>=2
        return (l,a,b,a,b)
    return (levels[0],x-20,y-20,u+20,v+20)


def read_path(p):
    return [tuple(map(int,row.split())) for row in p.read_text().splitlines()]


def run(channel,first,engine,base,dest,*reports):
    plan=json.loads((base/'plan.json').read_text())
    for f in [channel,first,engine]:assert sha(f)==plan['files'][f.name]
    names=plan['selected']
    bodies={n:(base/(n+'.route')).read_text() for n in names}
    current={n:read_path(base/(n+'.path')) for n in names}
    skip={n.encode() for n in names}|{b'net30864'}
    static=bytearray()
    with channel.open('rb') as fp:
        for row in fp:
            if row.split(b' ',1)[0] not in skip:static.extend(row)
    static.extend(''.join(geometry('net30864',first.read_text())).encode())
    exclusions=defaultdict(set)
    for report in reports:
        for item in marks(report):
            nets=[n for n in names if 'net:'+n in item[1].split()]
            if nets:exclusions[nets[-1]].add(nearest(item,current[nets[-1]]))
    print('SITES',dict(exclusions),flush=True)
    assert exclusions
    for name,blocked in sorted(exclusions.items()):
        fields=plan['nets'][name]
        blocked.update(tuple(row) for row in fields.get('blocked_nm',[]))
        fields['blocked_nm']=sorted(blocked)
        avoid=''.join('avoid '+' '.join(map(str,b))+' - 0\n' for b in sorted(blocked))
        obs=bytes(static)+avoid.encode()+b''.join(''.join(geometry(n,b)).encode() for n,b in bodies.items() if n!=name)
        start=current[name][0]
        suffix=fields.get('retained_landing',[current[name][-1]])
        complete=False
        for gap,pad in [(36,4200),(28,5100),(16,5500),(6,6200),(23,4200)]:
            while pressure()>14100:time.sleep(4)
            pts,note=solve(engine,obs,name,start,tuple(suffix[0]),gap,pad)
            fields['attempts'].append(note)
            if not pts:continue
            pts.extend(tuple(v) for v in suffix[1:])
            if pts==current[name] or not all(94000<=x<=113500 and 88500<=y<=279500 for l,x,y in pts):continue
            if len(set(pts))+sum(pts[k]==pts[k+1] for k in (0,len(pts)-2))!=len(pts):
                note['rejected']='repeated nonterminal points'
                print('REJECT',name,gap,[t for t in set(pts) if pts.count(t)>1],flush=True)
                continue
            changed=create(bodies[name],pts)
            z=stats(data(changed))
            if z['total_nm']>=fields['original']['total_nm'] or z['via_count']>=fields['original']['via_count']:continue
            bodies[name]=changed
            current[name]=pts
            fields.update(proposal=z)
            complete=True
            break
        print('REPLACEMENT',name,complete,fields['proposal']['total_nm'],fields['proposal']['via_count'],flush=True)
        fields['avoidance_solved']=complete
    for name in names:
        route=dest/(name+'.route')
        route.write_text(bodies[name])
        (dest/(name+'.path')).write_text(''.join(' '.join(map(str,k))+'\n' for k in current[name]))
        plan['nets'][name]['sha256']=sha(route)
    (dest/'ops.tsv').write_text(''.join(line for n in names for line in operations(bodies[n])))
    plan.update(parent_sha256=sha(base/'plan.json'),marker_inputs=[sha(p) for p in reports])
    plan['files']['ops.tsv']=sha(dest/'ops.tsv')
    (dest/'plan.json').write_text(json.dumps(plan,indent=2)+'\n')
    print('READY',len(exclusions),[sum(plan['nets'][n]['proposal'][k] for n in names) for k in ['total_nm','via_count']])


if __name__=='__main__':
    run(*map(Path,sys.argv[1:]))
