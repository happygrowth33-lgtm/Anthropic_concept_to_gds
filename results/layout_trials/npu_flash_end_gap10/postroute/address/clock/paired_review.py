"""Publish paired-inverter model comparisons only after checking the branch loads and timing logs."""
from pathlib import Path
import gzip, json, re, sys
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
import measure

def analyze(case,out,tag='paired'):
    counts={'paired':28,'matched':30,'capture':31}
    assert tag in counts
    base=case/'valid/clock'
    dest=root/'measured/clock'
    paired=base/tag
    proof=json.loads((dest/'branches.json').read_text())
    nets=json.loads((dest/'pair_nets.json').read_text())['intermediate']
    assert set(proof['intermediate_nets'])==set(nets) and len(nets)==6
    rows=[v for v in proof['changes'] if v['centre_hit']]
    if tag in ('matched','capture'):
        sites={v['name']:v for v in json.loads((dest/'sites.json').read_text())}
        for key in ['cp_d_band1_75','cp_d_band2_112','cp_d_band0_42'][:counts[tag]-28]:
            entry=sites[key]
            assert entry['screenable']
            rows.append(dict(entry,old=entry['cell'],new=entry['replacement']))
    expected_count=counts[tag]
    plan=[' '.join(str(r[key]) for key in ('name','old','new','x','y')) for r in rows]
    assert len(plan)==expected_count and plan==(paired/'plan.txt').read_text().splitlines()
    expect=[' '.join([r['name'],r['old'],r['new'],r['pins']['A']['net'],r['pins']['Y']['net']]) for r in rows]
    record=dict(approved=False,count=len(plan),parent_gds_changed=False,
                scope='Timing only with the same four write-valid lane views and re-used parent parasitics. No new route, extraction or approval.',corners={})
    rows=[]
    for c in ('TT','FF','SS'):
        if not (paired/(c+'.ok')).exists(): continue
        before=base/'balanced'
        old,trial=[measure.parent(d,c) for d in (before,paired)]
        inputs=[(d/f'{c}.inputs').read_text().splitlines() for d in (before,paired)]
        assert inputs[0][:6]==inputs[1][:6] and inputs[0][7]==inputs[1][7]
        assert inputs[1][6].startswith(measure.sha(paired/'plan.txt'))
        assert inputs[1][-1].startswith(measure.sha(dest/'branches.json'))
        data=(paired/f'{c}.log').read_bytes()
        log=data.decode()
        assert re.findall('^TRIAL_MASTER (.+)$',log,re.M)==expect
        assert f'SAME_BOUNDING_BOXES {expected_count}\n' in log and 'CLOCK_EVALUATED' in log
        def points(text):
            return {(a,b,d,e) for a,b,d,e in re.findall(r'^PAIR (\w+) (\w+) [-0-9.]+ (\S+) (\S+)$',text,re.M)}
        a,b=points((before/f'{c}.log').read_text()),points(log)
        assert len(a)==6064 and a==b
        trial['worst_negative']={}
        trial['transfers']={}
        for mode in ['max','min']:
            pts=[(float(v),a,b) for v,a,b in re.findall(rf'^NEG {mode} ([-0-9.]+) (\S+) (\S+)$',log,re.M)]
            trial['worst_negative'][mode]=min(pts,default=None)
            buckets={}
            for value,start,end in pts:
                if start.startswith('u_link/') and end.endswith('/ENA'):key='link_to_gate'
                elif start.startswith('u_rd.lane') and end.startswith('u_rd.l_d'):key='lane_to_band'
                elif start.startswith('u_adapter/') and end.startswith('u_link/'):key='adapter_to_link'
                elif start.startswith('u_rd.lane') and end.startswith('u_link/'):key='lane_to_link'
                elif start.startswith('u_link/') and end.startswith('u_rd.lane'):key='link_to_lane'
                else:key='other'
                buckets[key]=buckets.get(key,0)+1
            trial['transfers'][mode]=buckets
        (dest/f'{tag}_{c}.log.gz').write_bytes(gzip.compress(data,mtime=0))
        record['corners'][c]=trial
        for n,screen in [(19,old),(expected_count,trial)]:
            print(c,n,screen['setup_ps'],screen['hold_ps'],screen['max']['all_negative'],screen['min']['all_negative'],screen['min']['by_interface'])
            for entry in screen['lanes']:
                v=entry['bounds']
                rows.append([c,n,entry['lane'],screen['setup_ps'],screen['hold_ps'],screen['max']['all_negative'],
                             screen['min']['all_negative'],*[v[k]['slack_ps'] for k in ('out_setup','in_setup','out_hold','in_hold')],
                             sum(v[k]['negative'] for k in ('out_setup','in_setup')),sum(v[k]['negative'] for k in ('out_hold','in_hold'))])
    assert 'TT' in record['corners']
    (dest/('capture_timing.json' if tag=='capture' else tag+'.json')).write_text(json.dumps(record,indent=2)+'\n')
    measure.writecsv(out/('NPU-valid-'+{'paired':'clocks','matched':'receivers','capture':'capture'}[tag]+'-KO.csv'),['코너','교체 가정 셀 수','레인','상위 전체 내부 셋업 (ps)','상위 전체 내부 홀드 (ps)',
                     '상위 전체 셋업 위반 단자','상위 전체 홀드 위반 단자','레인→링크 셋업 (ps)','링크→레인 셋업 (ps)',
                     '레인→링크 홀드 (ps)','링크→레인 홀드 (ps)','해당 레인 양방향 셋업 위반','해당 레인 양방향 홀드 위반'],rows)
if __name__=='__main__':
    analyze(*map(Path,sys.argv[1:3]),*sys.argv[3:])
