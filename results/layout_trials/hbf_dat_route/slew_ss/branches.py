"""Require identical coverage and min/max endpoint sets before comparing branch headroom."""
import csv
import json
from pathlib import Path
import re
import sys
from collections import defaultdict

TARGET='u_wr.bank[1].u_data.m.col[3].u_ram/raddr[1]'
CELLS=['hold40244','hold40248','hold37774','place21202','place21201','place21200']


def parse(path,corner):
    text=path.read_text()
    assert all(flag in text for flag in ['ADDRESS_COMPLETE '+corner,'GRT_VALIDATED hbf_dat '+corner,
                                         'ADDRESS_INPUT_OK '+corner,'finished 0 peak'])
    assert not re.search('^\\[ERROR|stopping only this trial|Traceback',text,re.M)
    lines=defaultdict(dict)
    total={}
    for line in text.splitlines():
        if line.startswith('ADDRESS_PATH '):
            _,c,cell,kind,slack,src,dst=line.split()
            assert c==corner and dst not in lines[cell,kind]
            lines[cell,kind][dst]=(float(slack),src)
        if line.startswith('ADDRESS_COUNT '):
            _,c,cell,kind,n=line.split()
            assert c==corner and (cell,kind) not in total
            total[cell,kind]=int(n)
    assert len(total)==len(lines)==2*len(CELLS)
    for cell in CELLS:
        assert lines[cell,'min'].keys()==lines[cell,'max'].keys()
        for kind in ['min','max']:
            data=lines[cell,kind]
            assert TARGET in data and 0<len(data)==total[cell,kind]<512
    return lines


def report(folder,corners):
    data={c:parse(folder/c/'probe.log',c) for c in corners}
    rows=[]
    print('branches',corners)
    for cell in CELLS:
        sinks=set(data[corners[0]][cell,'min'])
        for corner,m in data.items():
            assert set(m[cell,'min'])==sinks
            for k in ['min','max']:
                r=m[cell,k]
                worst=min(sinks,key=lambda pin:r[pin])
                rows.append(dict(corner=corner,cell=cell,mode=k,endpoints=len(sinks),worst_endpoint=worst,
                                 worst_slack_ps=r[worst][0],target_slack_ps=r[TARGET][0]))
    (folder/'branches.json').write_text(json.dumps(rows,indent=2)+'\n')
    with (folder/'branches.csv').open('w',newline='') as fp:
        w=csv.DictWriter(fp,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print('BRANCH_SUMMARY',[(v['cell'],v['endpoints'],v['worst_slack_ps']) for v in rows if v['corner']=='FF' and v['mode']=='min'])


if __name__=='__main__':
    if not __debug__:raise RuntimeError('enable assertions')
    report(Path(sys.argv[1]),sys.argv[2:])
