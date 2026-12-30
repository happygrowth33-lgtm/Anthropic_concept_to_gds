"""Extract the slow-corner setup path, including existing hold cells and capture clock."""
import csv
import hashlib
import json
from pathlib import Path
import re
import sys


def inspect(p):
    text=p.read_text()
    assert 'GRT_ESTIMATE asap7 hbf_dat SS check_ps 1000' in text
    case=next(x for x in text.split('Startpoint: ') if x.startswith('u_wr.dr_a[1]$_DFFE_PP_\n') and 'Path Type: max' in x)
    src=case.splitlines()[0]
    end=case.split('Endpoint: ')[1].splitlines()[0]
    assert end=='u_wr.bank[1].u_data.m.col[3].u_ram'
    launch=case.partition(src+'/CLK')[0].splitlines()[-1].split()
    delay=float(launch[-2])
    steps=[]
    path=case.partition(src+'/CLK')[2].split('data arrival time')[0]
    for line in path.splitlines():
        m=re.fullmatch(r'\s*(?:\d+\s+[\d.]+\s+)?([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+[\^v]\s+(\S+)\s+\(([^)]+)\)',line)
        if not m:continue
        pin=m[4]
        steps.append(dict(pin=pin,master=m[5],slew_ps=float(m[1]),increment_ps=float(m[2]),
                          arrival_ps=float(m[3]),hold_named=bool(re.fullmatch('hold[0-9]+/Y',pin))))
    assert steps[0]['pin']==src+'/QN' and steps[-1]['pin']==end+'/raddr[1]'
    assert len(steps)==23
    arrival=steps[-1]['arrival_ps']
    hold=[s for s in steps if s['hold_named']]
    assert len(hold)==12
    required=float(re.search(r'([\d.]+)\s+data required time',case)[1])
    slack=float(re.search(r'([-\d.]+)\s+slack \(',case)[1])
    assert abs(arrival+slack-required)<.16
    assert abs(delay+sum(x['increment_ps'] for x in steps)-arrival)<.4
    cap=float(case.partition(end+'/clk')[0].splitlines()[-1].split()[-2])
    crpr=float(re.search(r'([-\d.]+)\s+[\d.]+\s+clock reconvergence pessimism',case)[1])
    setup=float(re.search(r'([-\d.]+)\s+[\d.]+\s+library setup time',case)[1])
    assert abs(cap+crpr+setup-required)<.16
    return dict(input_sha256=hashlib.sha256(p.read_bytes()).hexdigest(),source=src,target=end,
                launch_ps=delay,capture_ps=cap,crpr_ps=crpr,setup_adjustment_ps=setup,
                arrival_ps=arrival,required_ps=required,slack_ps=slack,data_ps=round(arrival-delay,1),
                hold_buffers=len(hold),hold_rows_ps=round(sum(k['increment_ps'] for k in hold),1),
                scope='Reported incremental delays include wiring. Removing buffers does not recover their sum.',
                ordered_path=steps)


def run(src,out):
    r=inspect(src)
    print({k:v for k,v in r.items() if k!='ordered_path'})
    (out/'setup.json').write_text(json.dumps(r,indent=2)+'\n')
    with (out/'HBF-DAT-SS-path-KO.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow(['순서','핀','셀','전이 시간 (ps)','증분 지연 (ps)','누적 시각 (ps)','hold 이름 버퍼'])
        for i,x in enumerate(r['ordered_path'],1):
            w.writerow([i,x['pin'],x['master'],x['slew_ps'],x['increment_ps'],x['arrival_ps'],'예' if x['hold_named'] else '아니요'])


if __name__=='__main__':
    if not __debug__:raise ValueError('enable assertions')
    run(*map(Path,sys.argv[1:]))
