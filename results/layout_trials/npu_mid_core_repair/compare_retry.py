"""Layer overflow and position samples are distinct. Compare like-numbered sample reports only."""
from collections import Counter
from pathlib import Path
import re,sys,hashlib,json
def snapshot(path):
    src=Counter()
    directions=Counter()
    marker_excess=Counter()
    inside=Counter()
    peak=Counter()
    data=path.read_bytes()
    lines=data.decode().splitlines()
    assert len(lines)%4==0
    for i in range(0,len(lines),4):
        typ,names,usage,bbox=lines[i:i+4]
        axis=typ.split()[2]
        assert typ.startswith('violation type:') and axis in ('Horizontal','Vertical')
        capacity,demand,overflow=map(int,re.findall(r'\d+',usage))
        assert demand-capacity==overflow and overflow>0
        x1,y1,x2,y2=map(float,re.findall(r'\d+\.\d+',bbox))
        x=(x1+x2)/2;y=(y1+y2)/2
        directions[axis]+=1
        marker_excess[axis]+=overflow
        peak[axis]=max(peak[axis],overflow)
        if x>=244 and y>=100:inside[axis]+=1
        if re.search(r'net:r_data\[',names):src[axis]+=1
    return {'file_digest':hashlib.sha256(data).hexdigest(),'reported_positions':sum(directions.values()),
        'positions_by_direction':dict(directions),'reported_overflow_sum':dict(marker_excess),
        'peak_reported_overflow':dict(peak),'at_x244_y100_or_higher':dict(inside),'touch_r_data':dict(src),
        'possible_truncation':any(n>=10000 for n in directions.values())}
def totals(raw):
    part=raw.rsplit('Final congestion report:',1)[-1].split('[INFO',1)[0]
    layers={key:int(value) for key,value in re.findall(r'^(M[1-7]|Total)\s+.*?/\s+\d+\s+/\s+(\d+)\s*$',part,re.M)}
    assert len(layers)>=7 and sum(n for k,n in layers.items() if k!='Total')==layers['Total']
    return layers
def analyze(old,new):
    db=old/'results/asap7/npu_mid_core/base'
    for line in (new/'source.sha256').read_text().splitlines():
        digest,name=line.split()
        with (db/name).open('rb') as src:
            assert hashlib.file_digest(src,'sha256').hexdigest()==digest
    base=old/'reports/asap7/npu_mid_core/base'
    run=(new/'route.log').read_text()
    data={'baseline_30_iterations':totals((old/'flow.log').read_text()),
      'baseline_5_sample':snapshot(base/'congestion-5.rpt'),'baseline_final_sample':snapshot(base/'congestion.rpt'),
      'same_cts_files':True,'trial_measured':'MID_MEASURED' in run,
      'scope':'Diagnostic only. Reported position files can be truncated at 10000 per orientation. Layer totals come from separate 3D reports with different iteration counts.'}
    if data['trial_measured']:
        data['trial_5_iterations']=totals(run)
        data['trial_5_sample']=snapshot(new/'congestion-5.rpt')
        data['trial_final_sample']=snapshot(new/'congestion.rpt')
        assert (new/'trial.guide').stat().st_size>0
    return data
if __name__=='__main__':
    old,new,dest=map(Path,sys.argv[1:])
    info=analyze(old,new)
    dest.write_text(json.dumps(info,indent=2)+'\n')
    for k,v in info.items():
        print(k,v if not isinstance(v,dict) else v.get('reported_overflow_sum',v))
