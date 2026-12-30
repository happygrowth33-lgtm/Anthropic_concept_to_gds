"""Check the follow-up M4 branch against the measured 73-cut M2 trial."""
from pathlib import Path
import gzip, json, re, shutil, sys
from collections import Counter
import review

root=review.root
measure=review.measure

def audit(t,prior,folder,out,source=None,change=None):
    assert (source is None)==(change is None)
    db=root/'measured'/('adjusted' if change else 'upper')
    for entry in ['route.ok','inputs']:measure.verify(t/entry)
    old,new=map(review.base,(prior,t))
    orig=json.loads((root/'measured/west/summary.json').read_text())
    assert orig['extracted_nets']==29300 and orig['components']==358662
    config=json.loads((folder/'plan.json').read_text())
    assert config['parent_def_sha256']==measure.sha(old/'6_final.def')==orig['digests']['6_final.def']
    assert config['log_sha256']==measure.sha(prior/'sta/TT.log')
    assert orig['digests']['6_final.sdc']==measure.sha(new/'6_final.sdc')
    plan=config['plan']
    assert len(plan)==20 and not config['skipped']
    for field in ('end','new','old','name','net'):assert len(set(w[field] for w in plan))==20
    focus={w['end'] for w in plan}
    assert Counter(pin[-1] for pin in focus)=={'D':9,'A':11}
    assert all(w['name'].startswith('upper_') and w['longest'][1]=='M4' for w in plan)
    if change:
        from gap_review import verify_adjustment
        record=verify_adjustment(t,source,change,folder,db)
    else:
        record=review.physical(old,new,plan,'M4')
    record.update(approved=False,exported_gds=False,extracted_nets=None,swaps=len(plan),parent_def_sha256=config['parent_def_sha256'],
                  scope='New M4 branch following the M2 data trial. No credit for uncompleted checks.',
                  digests={},corners={},regions={})
    print('UPPER_PHYSICAL',record['unmodified_nets'],record['added_vias'],record['m2_added_nm'],record['m3_added_nm'],record['m4_removed_nm'],flush=True)
    db.mkdir(exist_ok=True)
    for f in ['plan.json','wires.tsv','sites.txt']:shutil.copyfile(folder/f,db/f)
    def log(k):
        raw=(t/(k+'.log')).read_bytes()
        assert b'finished 0 peak' in raw and b'[ERROR' not in raw
        (db/(k.replace('/','_')+'.log.gz')).write_bytes(gzip.compress(raw,mtime=0))
        return raw.decode()
    if change:
        first=log('end_gap')
        assert first.count('OUTPUT_SHIFT ')==2
        for r in record['access_repair']['changes'].values():
            assert f"OUTPUT_SHIFT {r['net']} {r['before_nm']} {r['after_nm']}" in first
    else:
        first=log('insert')
        assert 'WEST_PLACED 358662 20' in first and 'WEST_ROUTED 20' in first and first.count('STAGE_WEST ')==20
    for ext in ('def','odb','v','sdc'):
        k='6_final.'+ext
        record['digests'][k]=measure.sha(new/k)
    if (t/'extract.ok').exists():
        measure.verify(t/'extract.ok')
        text=log('extract')
        assert 'Extract 29320 nets' in text and 'WEST_EXTRACTED' in text
        assert measure.sha(old/'6_final.spef')==orig['digests']['6_final.spef']
        record['digests']['6_final.spef']=measure.sha(new/'6_final.spef')
        record['parasitics']=review.capacitance(old,new,plan)
        record['extracted_nets']=29320
        print('UPPER_CONNECTED',len(record['parasitics']),record['extracted_nets'],flush=True)
    for group,count in [('inverter',11),('register',9)]:
        if not (t/(group+'.ok')).exists():continue
        measure.verify(t/'window.inputs')
        measure.verify(t/(group+'.ok'))
        text=log(group)
        assert f'WEST_BOX_DONE {group} 20\n' in text
        exam=re.search(rf'^WINDOW_PHYSICAL {group} 10000 (\d+) (\d+) {count} 29322$',text,re.M)
        assert exam
        box,size=re.search(rf'^WEST_DRC {group} ([\d ]+) (\d+)$',text,re.M).groups()
        raw=(new/(group+'.drc')).read_bytes()
        assert len(raw)==int(size)
        markers=raw.count(b'violation type:')
        assert not raw or markers>0
        region=list(map(int,box.split()))
        x,y,u,v=region
        assert sum(x+500<=p['x'] and p['x']+1188<=u-500 and y+500<=p['y'] and p['y']+270<=v-500
                   and y+500<=p['m4']<=v-500 for p in plan)==count
        record['regions'][group]=dict(halo_nm=10000,targets=count,removed_passive=int(exam[1]),
                                      retained_passive=int(exam[2]),box_nm=region,bytes=len(raw),markers=markers)
        (db/(group+'.drc')).write_bytes(raw)
        print('UPPER_LOCAL',group,count,markers)
    if len(record['regions'])==2:measure.verify(t/'check.ok')
    rows=[]
    for c in ('TT','FF','SS'):
        if not (t/f'sta/{c}.ok').exists():continue
        data=measure.parent(t/'sta',c)
        text=log('sta/'+c)
        assert f'TRUNK_TIMING {c}' in text
        assert (t/f'sta/{c}.inputs').read_text().splitlines()[:5]==(prior/f'sta/{c}.inputs').read_text().splitlines()[:5]
        s=measure.stats(text,'npu_flash_end',c)
        data['metrics']=s
        assert measure.sha(prior/f'sta/{c}.log')==orig['corners'][c]['log_sha256']
        prev=review.fails((prior/f'sta/{c}.log').read_text())
        now=review.fails(text)
        assert len(prev)==orig['corners'][c]['metrics']['slew_violations'] and len(now)==s['slew_violations']
        solved=prev.keys()-now.keys()
        added=now.keys()-prev.keys()
        data['slew_change']=dict(previous=len(prev),cleared=len(solved),new=len(added),current=len(now),
                                 targeted_cleared=len(solved&focus),new_pins=sorted(added))
        record['corners'][c]=data
        if c=='TT':
            assert focus<=prev.keys()
            points=[]
            for w,r in zip(plan,record['parasitics']):
                assert prev[w['end']]==w['slack']
                points.append([w['name'],w['net'],w['end'],w['x']/1000,w['y']/1000,r['original_fF'],r['source_fF'],r['new_fF'],
                               prev[w['end']],now.get(w['end'],'충족'),now.get(w['name']+'/A','충족')])
            record['remaining_tt_by_pin']=dict(Counter(pin.rsplit('/',1)[1] for pin in now))
            measure.writecsv(out/'NPU-valid-M4-sites-KO.csv',['버퍼','기존 신호망','도착 핀','버퍼 X (µm)','버퍼 Y (µm)','기존 배선 (fF)','분할 후 기존 구동부 (fF)','버퍼 출력부 (fF)','기존 핀 전이 여유 (ps)','변경 후 전이 여유 (ps)','버퍼 입력 전이 여유 (ps)'],points)
        row=[c,data['setup_ps'],data['hold_ps'],data['max']['all_negative'],data['min']['all_negative'],
             len(prev),len(solved),len(added),len(now),int(s['cap_violations']),s['setup_in_ps'],s['setup_out_ps']]
        rows.append(row)
        print('UPPER_STA',*row)
    if rows:measure.writecsv(out/'NPU-valid-M4-KO.csv',['코너','내부 셋업 (ps)','내부 홀드 (ps)','셋업 미달','홀드 미달','기존 전이 위반','해소','신규','남은 전이 위반','부하 위반','입력 셋업 (ps)','출력 셋업 (ps)'],rows)
    if (t/'rules/TT.ok').exists():
        for k in ['ok','inputs']:measure.verify(t/f'rules/TT.{k}')
        text=log('rules/TT')
        assert 'COMMON_TT_DONE TT' in text
        s=measure.stats(text,'npu_flash_end','TT')
        for k in ['setup_reg_ps','hold_reg_wns_ps','slew_violations','cap_violations']:
            assert record['corners']['TT']['metrics'][k]==s[k]
        record['common_tt_pin_setup_ps']=s['setup_pins_rule_ps']
    (db/'summary.json').write_text(json.dumps(record,indent=2)+'\n')
if __name__=='__main__':audit(*map(Path,sys.argv[1:]))
