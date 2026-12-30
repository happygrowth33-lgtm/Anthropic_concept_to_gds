"""Reconcile measured input setup/hold pairs and estimate sensitivity to lane clock shifts."""
from pathlib import Path
import csv
import gzip
import json
import hashlib
import re
import sys
from collections import Counter

folder=Path(__file__).resolve().parent


def check(path):
    rows={}
    for line in path.read_text().splitlines():
        digest,name=line.split('  ',1)
        with open(name,'rb') as f:
            assert hashlib.file_digest(f,'sha256').hexdigest()==digest
        rows[Path(name).name]=digest
    return rows


def audit(data,all_pins):
    selected=json.loads((folder/'selected/selected.json').read_text())
    runs=[]
    for loc in [data,all_pins]:
        assert check(loc/'inputs.sha256')['lane_clock.odb']==selected['odb_sha256']
        assert len(check(loc/'r2.ok'))==2
        raw=(loc/'r2.log').read_text()
        assert 'finished 0 peak' in raw and 'WINDOW_COMPLETE' in raw and '[ERROR' not in raw
        assert 'worst slack max '+str(selected['setup_ps']) in raw and 'worst slack min '+str(selected['hold_ps']) in raw
        runs.append(raw)
    assert 'INTERFACE_COMPLETE' in runs[1]
    def extract(raw,scope):
        result={}
        for mode,v,launch,lane,endpoint in re.findall(
            r'^'+scope+r'_POINT (max|min) (\S+) (\S+) u_rd\.lane\[([0-3])\]\.u_lane/(\S+)$',raw,re.M):
            i=int(lane)
            assert (i,endpoint,mode) not in result
            result[i,endpoint,mode]=float(v),launch
        for mode in ['max','min']:
            assert sum(m==mode for i,endpoint,m in result)==int(re.search('^'+scope+'_COUNT '+mode+r' (\d+)$',raw,re.M)[1])
        return result
    small=extract(runs[0],'LANE')
    full=extract(runs[1],'FULL')
    assert small==extract(runs[1],'LANE') and len(small)==2*2052
    assert all(full[k]==pair for k,pair in small.items())
    assert len(full)==2*2388
    rows=[]
    lanes=[]
    for i in range(4):
        pins=sorted({k for lane,k,m in full if lane==i})
        assert len(pins)==597
        assert {'r_valid',*(f'r_data[{b}]' for b in range(512))}.issubset(pins)
        lo=min((full[i,p,'min'][0],p) for p in pins)
        hi=min((full[i,p,'max'][0],p) for p in pins)
        assert hi[1]=='r_valid' and hi[0]<0<lo[0]
        assert abs(lo[0]-selected[f'lane{i}_hold_ps'])<.00011
        assert abs(hi[0]-selected[f'lane{i}_setup_ps'])<.00011
        shift=-hi[0]
        risks=Counter()
        guard=Counter()
        for p in pins:
            late,src_late=full[i,p,'max']
            early,src_early=full[i,p,'min']
            need=max(0,shift-early)
            if need:risks[p.split('[')[0]]+=1
            if early<shift+20:guard[p.split('[')[0]]+=1
            rows.append(dict(lane=i,pin=p,setup_from=src_late,setup_ps=late,hold_from=src_early,hold_ps=early,
                ideal_capture_shift_ps=shift,hold_if_shifted_ps=round(early-shift,5),
                min_extra_delay_for_zero_hold_ps=round(need,5)))
        lanes.append(dict(lane=i,setup_ps=hi[0],hold_ps=lo[0],hold_pin=lo[1],
            setup_deficits={p:full[i,p,'max'][0] for p in pins if full[i,p,'max'][0]<0},
            shift_ps=shift,hold_at_risk=dict(risks),pins_at_risk=sum(risks.values()),below_20ps=sum(guard.values())))
    report=dict(scope='1 GHz, TT estimated placement parasitics, selected four-buffer ODB and R2 views. One worst path per timed input and mode. Sensitivity changes the capture time only, with fixed launch, input path, slew and clock pessimism. Excludes outgoing paths and is not a measured ECO.',
        selected_odb=selected['odb_sha256'],data_and_valid=2052,timed_lane_inputs=len(rows),
        setup_negative=sum(r['setup_ps']<0 for r in rows),hold_negative=sum(r['hold_ps']<0 for r in rows),
        shift_negative=sum(r['hold_if_shifted_ps']<0 for r in rows),
        shift_less_than_20=sum(r['hold_if_shifted_ps']<20 for r in rows),lanes=lanes)
    with (folder/'selected/inputs.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=rows[0],lineterminator='\n')
        w.writeheader()
        w.writerows(rows)
    (folder/'selected/inputs.json').write_text(json.dumps(report,indent=2)+'\n')
    for raw,tag in zip(runs,['data','full']):
        (folder/f'selected/inputs-{tag}.log.gz').write_bytes(gzip.compress(raw.encode(),mtime=0))
    print(report['timed_lane_inputs'],report['setup_negative'],report['hold_negative'],report['shift_negative'],report['shift_less_than_20'])


if __name__=='__main__':
    audit(*map(Path,sys.argv[1:]))
