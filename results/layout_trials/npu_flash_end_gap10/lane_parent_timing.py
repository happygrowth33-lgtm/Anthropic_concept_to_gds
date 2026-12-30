"""Reconcile all TT negative slack with the lane-only input measurements."""
import csv
import gzip
import hashlib
import json
import re
import sys
from pathlib import Path

dest=Path(__file__).resolve().parent/'selected/drive'


def verify(path):
    result={}
    for line in path.read_text().splitlines():
        h,name=line.split('  ',1)
        f=Path(name)
        with f.open('rb') as stream:
            assert hashlib.file_digest(stream,'sha256').hexdigest()==h
        key=f.name
        if f.name=='npu_rd_lane_TT.lib':
            key=('R2/' if '/r2/sta/views/' in str(f) else 'original/')+f.name
        assert key not in result
        result[key]=h
    return result


def analyze(folder):
    selected=json.loads((dest/'result.json').read_text())
    files=verify(folder/'inputs.sha256')
    logs=verify(folder/'r2.ok')
    assert files['resized.odb']==selected['odb_sha256']
    with gzip.open('gds/views/npu_rd_lane/npu_rd_lane_TT.lib.gz') as lib:
        assert hashlib.file_digest(lib,'sha256').hexdigest()==files['R2/npu_rd_lane_TT.lib']
    assert 'lane_parent_paths.tcl' in files
    text=(folder/'r2.log').read_text()
    assert 'PARENT_ANALYSIS_COMPLETE' in text and '[ERROR' not in text and 'finished 0 peak' in text
    assert 'FULL_COUNT max 2388' in text and 'FULL_COUNT min 2388' in text
    slack={k:float(v) for k,v in re.findall(r'^worst slack (\S+) (\S+)$',text,re.M)}
    tns={k:float(v) for k,v in re.findall(r'^tns (\S+) (\S+)$',text,re.M)}
    points=re.findall(r'^PARENT_NEG ([-.0-9]+) (\S+) (\S+)$',text,re.M)
    n,total=re.search(r'^PARENT_NEG_END (\d+) (\S+)$',text,re.M).groups()
    assert len(points)==int(n)==len({item[2] for item in points})==13
    assert sum(1 for _ in re.finditer(r'slack \(VIOLATED\)',text.split('PARENT_NEG_END')[1]))==len(points)
    assert abs(sum(float(p[0]) for p in points)-float(total))<0.0001
    assert abs(tns['max']-float(total))<0.0001 and tns['min']==0 and slack['min']>0
    assert abs(min(float(p[0]) for p in points)-slack['max'])<0.0001
    data=[]
    by_endpoint={}
    for value,start,end in points:
        assert float(value)<0
        if end.startswith('u_rd.lane['):
            cat='link_to_lane'
        elif start.startswith('u_rd.lane['):
            cat='lane_to_link'
        elif end.startswith('u_link/'):
            cat='external_to_link'
        else:
            assert end.startswith('u_adapter/')
            cat='external_to_adapter'
        data.append(dict(group=cat,setup_ps=float(value),startpoint=start,endpoint=end))
        by_endpoint[end]=float(value)
    with (dest/'pins.csv').open() as f:
        pins=list(csv.DictReader(f))
    assert len(pins)==2388
    negative={f"u_rd.lane[{e['lane']}].u_lane/{e['pin']}":float(e['setup_after_ps']) for e in pins if float(e['setup_after_ps'])<0}
    assert negative=={k:v for k,v in by_endpoint.items() if k.startswith('u_rd.lane[')}
    groups={}
    for cat in sorted({d['group'] for d in data}):
        a=[p['setup_ps'] for p in data if p['group']==cat]
        groups[cat]=dict(paths=len(a),worst_ps=min(a),total_ps=round(sum(a),5))
    limits={}
    for lane in (0,3):
        fwd=by_endpoint[f'u_rd.lane[{lane}].u_lane/r_valid']
        rev=by_endpoint[f'u_link/wr_a[{lane}]']
        limits[str(lane)]=dict(sum_ps=round(fwd+rev,5),
                               best_possible_worst_setup_ps=round((fwd+rev)/2,6))
    summary=dict(scope='1 GHz TT on the saved 12f placement with R2 Liberty. Estimated RC. One worst path per endpoint.',
                 inputs=files,raw_log_sha256=logs['r2.log'],negative_endpoints=len(points),slack_ps=slack,tns_ps=tns,
                 groups=groups,fixed_delay_clock_bound=limits,
                 bound_scope='If only the relative capture clock changes by d, the two slacks change by +d and -d. Their mean bounds the smaller slack from above. New data delays or clock transitions require remeasurement.')
    with (dest/'parent_paths.csv').open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(data[0]),lineterminator='\n')
        writer.writeheader()
        writer.writerows(data)
    (dest/'parent_paths.json').write_text(json.dumps(summary,indent=2)+'\n')
    (dest/'parent_paths.log.gz').write_bytes(gzip.compress(text.encode(),mtime=0))
    print(groups,limits)


if __name__=='__main__':
    analyze(Path(sys.argv[1]))
