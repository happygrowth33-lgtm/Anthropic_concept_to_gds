"""Compare the paired TT CTS timing logs. Input is the output directory for lane_paths.tcl."""
from pathlib import Path
import csv
import hashlib
import json
import re
import shutil
import sys


def check_file(f):
    marks={}
    for line in f.read_text().splitlines():
        h,path=line.split('  ',1)
        with Path(path).open('rb') as stream:assert hashlib.file_digest(stream,'sha256').hexdigest()==h
        marks[Path(path)]=h
    return marks


def parse(folder,variant):
    log=folder/(variant+'.log')
    assert log in check_file(folder/(variant+'.ok'))
    txt=log.read_text()
    assert f'END_ANALYSIS_COMPLETE {variant}' in txt and 'finished 0 peak MiB' in txt
    assert '[ERROR' not in txt and 'could not find' not in txt
    models=dict(re.findall(r'^END_MODEL (\S+) (\S+)',txt,re.M))
    assert len(models)==3 and models['npu_rd_lane'].startswith('/tmp/r2/' if variant=='r2' else '/tmp/runs/')
    main,other=txt.split('END_SETUP_PATHS\n')
    summary={'models':models}
    results={}
    assert main.count('END_GROUP ')==10
    for scope,sense,body in re.findall(r'END_GROUP (\S+) (max|min)\n(.+?)(?=END_GROUP |END_STA_COMPLETE)',main,re.S):
        path_type={'max':'setup','min':'hold'}[sense]
        group=scope.replace('\\','')
        slack=float(re.search(r'(-?[\d.]+) +slack \(',body)[1])
        if group=='whole':
            assert slack==float(re.search('worst slack '+sense+r' (-?[\d.]+)',body)[1])
            summary[path_type+'_ps']=slack
            summary[path_type+'_tns_ps']=float(re.search('tns '+sense+r' (-?[\d.]+)',body)[1])
        else:
            lane=int(re.search(r'lane\[(\d+)\]',group)[1])
            assert 'Endpoint: '+group+' ' in body
            row=results.setdefault(lane,{'lane':lane})
            row[path_type+'_ps']=slack
            pins=re.findall(re.escape(group)+r'/(\S+) \(npu_rd_lane\)',body)
            assert len(pins)==2 and pins[1]=='clk',pins
            row[path_type+'_pin']=pins[0]
            if path_type=='setup':
                arrival=float(re.search(r'([\d.]+)   data arrival time',body)[1])
                required=float(re.search(r'([\d.]+)   data required time',body)[1])
                assert abs(required-arrival-slack)<0.0003
                row.update(arrival_ps=arrival,required_ps=required)
    assert sorted(results)==list(range(4))
    summary['lanes']=[results[i] for i in range(4)]
    paths=other.split('END_HOLD_PATHS')[0]
    bad=re.findall(r'(-[\d.]+) +slack \(VIOLATED\)',paths)
    if len(bad)<80:assert abs(sum(map(float,bad))-summary['setup_tns_ps'])<=0.001+0.0001*len(bad)
    summary['reported_negative_setup_endpoints']=len(bad)
    return summary


def main(folder):
    out=Path(__file__).resolve().parent
    hashes=check_file(folder/'inputs.sha256')
    original=parse(folder,'baseline')
    new=parse(folder,'r2')
    cts=json.loads((out/'cts.json').read_text())['trial']
    assert cts['setup_ps']==original['setup_ps'] and cts['hold_ps']==original['hold_ps']
    assert {k:v for k,v in new['models'].items() if k!='npu_rd_lane'}=={k:v for k,v in original['models'].items() if k!='npu_rd_lane'}
    detail=[]
    for before,after in zip(original['lanes'],new['lanes']):
        assert before['lane']==after['lane']
        row={'lane':before['lane']}
        for k in ['setup_ps','hold_ps','arrival_ps','required_ps']:
            row[k+'_baseline']=before[k]
            row[k+'_r2']=after[k]
            row[k+'_delta']=round(after[k]-before[k],4)
        detail.append(row)
    with (out/'lane_slack.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(detail[0]),lineterminator='\n')
        w.writeheader()
        w.writerows(detail)
    records={k.name+('_r2' if '/r2/' in str(k) else ''):v for k,v in hashes.items()}
    assert len(records)==len(hashes)
    summary=dict(scope='Placement parasitics on one balanced CTS database. TT at 1000 ps. Only the read lane Liberty model changes.',sha256=records,baseline=original,r2=new)
    for tag in ('r2','baseline'):shutil.copyfile(folder/(tag+'.log'),out/('lane_'+tag+'.log'))
    (out/'lane_slack.json').write_text(json.dumps(summary,indent=2)+'\n')
    for s in (original,new):print({k:v for k,v in s.items() if k not in ['models','lanes']})
    print([(r['lane'],r['setup_ps_r2'],r['hold_ps_r2']) for r in detail])


if __name__=='__main__':
    main(Path(sys.argv[1]).resolve())
