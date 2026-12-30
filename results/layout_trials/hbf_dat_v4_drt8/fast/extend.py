"""Retain the original local landing from M1 to M3 if the M2 endpoint is boxed in by power."""
from pathlib import Path
import json
import re
import sys
import shutil
import time
from cluster import targets, get_nets, geometry, create, solve, pressure, data, graph, sha, stats, operations


def retained(signal,terminal):
    old=data(signal)
    x,y=terminal
    endpoint=('M1',x,y)
    assert endpoint in graph(old)
    assert ('M1',str(x),str(y),'via','VIA12','','','') in old
    access={(int(a),int(b)) for l,a,b,t,c,*_ in old if (l,t,c)==('M2','via','VIA23')}
    ends={x}
    for l,a,b,t,c,d,*_ in old:
        if l=='M2' and t=='wire' and int(b)==int(d)==y and x in (int(a),int(c)):
            ends.update([int(a),int(c)])
    via,=[p for p in access if p[1]==y and p[0] in ends]
    assert via[0]%36==9
    return [(3,*via),(2,*via),(2,x,y)]


def run(src,report,channel,first,engine,base,out):
    initial=json.loads((base/'plan.json').read_text())
    for path in (src,report,channel,first,engine):assert sha(path)==initial['files'][path.name]
    names=targets(report)
    old=get_nets(src,names)
    records=initial['nets']
    pending=[k for k in names if not records[k]['selected']]
    assert len(pending)==3
    for name in initial['selected']:
        for ext in ('.path','.route'):shutil.copyfile(base/(name+ext),out/(name+ext))
    skip={n.encode() for n in initial['selected']}|{b'net30864'}
    obstacles=bytearray()
    with channel.open('rb') as f:
        for line in f:
            if line.split(b' ',1)[0] not in skip:
                obstacles.extend(line)
    obstacles.extend(''.join(geometry('net30864',first.read_text())).encode())
    for name in initial['selected']:
        obstacles.extend(''.join(geometry(name,(base/(name+'.route')).read_text())).encode())
    for name in pending:
        current=records[name]
        start,finish=sorted(current['contacts'],key=lambda p:p[1])
        end=retained(old[name],finish)
        print(name,'LANDING',end,flush=True)
        for gap,pad in [(36,4500),(28,5100),(16,5500),(6,6500)]:
            while pressure()>14085:time.sleep(5)
            pts,note=solve(engine,obstacles,name,(2,*start),end[0],gap,pad)
            current['attempts'].append(note)
            if not pts:continue
            pts+=end[1:]
            if pts[-3]==pts[-4]:continue
            prop=create(old[name],pts)
            z=stats(data(prop))
            if z['total_nm']>=current['original']['total_nm'] or z['via_count']>=current['original']['via_count']:continue
            path=out/(name+'.route')
            path.write_text(prop)
            (out/(name+'.path')).write_text(''.join(' '.join(map(str,k))+'\n' for k in pts))
            current.update(selected=True,proposal=z,retained_landing=end,sha256=sha(path))
            # Keep the earlier path blocked as a conservative reservation.
            obstacles.extend(''.join(geometry(name,prop)).encode())
            break
        print('EXTEND',name,current['selected'],[t['status'] for t in current['attempts']],flush=True)
    selected=[n for n,t in records.items() if t['selected']]
    assert set(initial['selected'])<=set(selected)
    ops=''.join(op for n in selected for op in operations((out/(n+'.route')).read_text()))
    (out/'ops.tsv').write_text(ops)
    initial.update(selected=selected,nets=records)
    initial['files']['ops.tsv']=sha(out/'ops.tsv')
    initial['files']['base_plan']=sha(base/'plan.json')
    (out/'plan.json').write_text(json.dumps(initial,indent=2)+'\n')
    print('PLANNED',len(selected),[(sum(records[n][k]['total_nm'] for n in selected),sum(records[n][k]['via_count'] for n in selected)) for k in ('original','proposal')])


if __name__=='__main__':
    run(*map(Path,sys.argv[1:]))
