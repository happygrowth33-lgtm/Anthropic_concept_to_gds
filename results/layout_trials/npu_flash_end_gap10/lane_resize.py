"""Check the valid driver sweep, saved database, independent placement check and fresh timings."""
from pathlib import Path
import gzip
import json
import re
import sys
import csv
from lane_windows import check,folder


def parse(log):
    text=log.read_text()
    assert '[ERROR' not in text and 'RESIZE_COMPLETE' in text and 'finished 0 peak' in text
    result={}
    for name,x,y,body in re.findall(r'^DRIVE_TEST (\S+) (\S+) (\S+)\n(.*?)^DRIVE_DONE \1$',text,re.M|re.S):
        assert name not in result and x==y
        row=dict(strength=x)
        for mode,side in [('max','setup'),('min','hold')]:
            row[side+'_ps']=float(re.search(r'^worst slack '+mode+' ([-0-9.]+)$',body,re.M)[1])
            row[side+'_tns_ps']=float(re.search(r'^tns '+mode+' ([-0-9.]+)$',body,re.M)[1])
            slacks=list(map(float,re.search(r'^DRIVE_SLACK '+mode+r' (.+)$',body,re.M)[1].split()))
            assert len(slacks)==4
            for i,v in enumerate(slacks):
                row[f'valid_{i}_{side}_ps']=v
        row['electrical_violations']=body.split('DRIVE_ELECTRICAL')[1].count('VIOLATED')
        result[name]=row
    return result


def run(work):
    first=work/'resize'
    variant=work/'saved12f'
    fresh=work/'recheck12f'
    dest=folder/'selected/drive'
    dest.mkdir(exist_ok=True)
    params=json.loads((folder/'selected/selected.json').read_text())
    for d in (first,variant):
        check(d/'r2.ok')
        assert check(d/'inputs.sha256')['lane_clock.odb']==params['odb_sha256']
    trial=parse(first/'r2.log')
    assert len(trial)==10 and trial.pop('restore')==trial['original']
    baseline=trial['original']
    assert params['setup_ps']==baseline['setup_ps'] and params['hold_ps']==baseline['hold_ps']
    best=max((r for r in trial.values() if r['hold_ps']>=20 and r['electrical_violations']==0),
             key=lambda r:(r['setup_ps'],r['setup_tns_ps']))
    assert best['strength']=='12f'
    assert best==parse(variant/'r2.log')['selected']
    digest=check(variant/'placement.ok')['resized.odb']
    assert check(variant/'r2.ok')['resized.odb']==digest
    place=(variant/'placement.log').read_text()
    for entry in ['FLASH_REOPENED 4 38290','FLASH_PLACEMENT_OK','DRIVER_REOPENED','finished 0 peak']:
        assert entry in place
    assert place.count('DRIVER_VALID ')==2
    check(fresh/'r2.ok')
    assert check(fresh/'inputs.sha256')['resized.odb']==digest
    raw=(fresh/'r2.log').read_text()
    assert 'INTERFACE_COMPLETE' in raw and 'finished 0 peak' in raw
    for mode,side in [('max','setup'),('min','hold')]:
        assert float(re.search(r'^worst slack '+mode+' ([-0-9.]+)$',raw,re.M)[1])==best[side+'_ps']
        assert float(re.search(r'^tns '+mode+' ([-0-9.]+)$',raw,re.M)[1])==best[side+'_tns_ps']
    old={}
    with (folder/'selected/inputs.csv').open() as f:
        for row in csv.DictReader(f):
            old[row['lane'],row['pin']]=row
    full={}
    for mode,v,source,lane,pin in re.findall(r'^FULL_POINT (max|min) (\S+) (\S+) u_rd\.lane\[([0-3])\]\.u_lane/(\S+)$',raw,re.M):
        k=(lane,pin)
        assert k in old and mode not in full.get(k,{})
        full.setdefault(k,{})[mode]=float(v)
        side='setup' if mode=='max' else 'hold'
        assert source==old[k][side+'_from']
    assert len(full)==len(old)==2388
    changed=[]
    rows=[]
    for k,before in old.items():
        new=full[k]
        previous={mode:float(before[side+'_ps']) for mode,side in [('max','setup'),('min','hold')]}
        if previous!=new:changed.append(k)
        if k[1]=='r_valid':
            for mode,side in [('max','setup'),('min','hold')]:
                assert abs(best['valid_'+k[0]+'_'+side+'_ps']-new[mode])<.0001
        rows.append(dict(lane=k[0],pin=k[1],setup_before_ps=previous['max'],setup_after_ps=new['max'],
                         hold_before_ps=previous['min'],hold_after_ps=new['min']))
    print('Timing differences',len(changed),changed[:6])
    assert sorted(changed)==[('1','r_valid'),('2','r_valid')]
    report=dict(scope='Selected 12f drive at two existing valid buffers, TT 1 GHz on R2 with estimated placement RC. No detailed routing, no signoff.',
        parent_sha256=params['odb_sha256'],odb_sha256=digest,check_placement=True,instances=38290,
        matched_inputs=len(rows),changed=changed,setup_negative=sum(r['setup_after_ps']<0 for r in rows),
        hold_negative=sum(r['hold_after_ps']<0 for r in rows),
        original=baseline,selected=best,variants=len(trial),
        delta_setup_ps=round(best['setup_ps']-baseline['setup_ps'],4),
        delta_setup_tns_ps=round(best['setup_tns_ps']-baseline['setup_tns_ps'],4))
    for name,data in [('sweep',list(trial.values())),('pins',rows)]:
        with (dest/(name+'.csv')).open('w',newline='') as f:
            writer=csv.DictWriter(f,fieldnames=data[0],lineterminator='\n')
            writer.writeheader()
            writer.writerows(data)
    (dest/'result.json').write_text(json.dumps(report,indent=2)+'\n')
    for d,file,name in [(first,'r2','sweep'),(variant,'r2','save'),(variant,'placement','placement'),(fresh,'r2','reopened')]:
        (dest/(name+'.log.gz')).write_bytes(gzip.compress((d/(file+'.log')).read_bytes(),mtime=0))
    print('Setup',best['setup_ps'],'hold',best['hold_ps'],'setup TNS',best['setup_tns_ps'],'negative input slacks',report['setup_negative'])


if __name__=='__main__':
    run(Path(sys.argv[1]))
