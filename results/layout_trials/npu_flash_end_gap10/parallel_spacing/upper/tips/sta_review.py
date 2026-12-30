"""Check all captured STA bindings, nominal replay and paired model deltas."""
from pathlib import Path
from collections import Counter
import json,sys,hashlib,csv
from decimal import Decimal
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parents[1]/'extracted'))
from audit import metrics,digest
if not __debug__:raise ValueError('enable assertions')
def read(p):return json.loads(p.read_text())
def manifest(p):
    items=p.read_text().splitlines()
    for row in items:
        a,b=row.split('  ',1)
        assert digest(Path(b))==a,b
    return items
def observe(p):
    raw=p.read_text()
    assert '[ERROR' not in raw and 'stopping only this trial' not in raw
    assert 'finished 0 peak' in raw and 'C3_TIMING ' in raw
    counters=metrics(p)
    rows=[s for s in raw.splitlines() if s.startswith(('SIGNOFF ','NEAREST ','NEG ','NEG_TOTAL ','PAIR '))]
    samples={(f[1],f[2],f[4],f[5]):float(f[3]) for f in (s.split() for s in rows if s.startswith('PAIR '))}
    assert len(samples)==6064
    assert sum(s.startswith('NEG max ') for s in rows)==counters['metrics']['negative_max']
    assert sum(s.startswith('NEG min ') for s in rows)==counters['metrics']['negative_min']
    assert len(counters['worst'])==2
    return counters,rows,samples
def compare(q,old,db,dest,paired):
    src=q/'verified'
    ex=q/'rcx'
    d=read(here/'measured/summary.json')
    assert d['odb']==digest(db/'odb/6_final.odb')
    assert d['gate_netlist']==digest(db/'odb/6_final.v')
    assert read(ex/'spef.json')['same_except_date']
    cp=read(ex/'paired.json')['counts']
    assert (cp['records'],cp['SIGNAL_cap_changes'],cp['CLOCK_cap_changes'])==(29402,2910,14)
    caps=list(csv.DictReader((ex/'paired.csv').open()))
    diff=sum(Decimal(x['difference_fF']) for x in caps if x['use']=='CLOCK')
    summary=dict(layout=d['layout'],approved=False,clock_ff=str(diff),changes=cp,complete=paired,nominal={},sensitivity={})
    table=[]
    for c in ('FF','TT','SS'):
        views=manifest(src/(c+'.bound'))
        assert len(views)==5 and views==manifest(old/(c+'.inputs'))[:5]
        assert '/valid/views/npu_rd_lane_'+c+'.lib' in views[0]
        def case(tag,sp):
            p=src/tag
            manifest(p.with_suffix('.ok'))
            binding=read(p.with_suffix('.mounts.json'))
            assert binding['corner']==c and binding['tag']==tag
            assert Path(binding['odb'])==db/'odb/6_final.odb' and Path(binding['model'])==sp
            files=manifest(p.with_suffix('.inputs'))
            assert files[:5]==views==binding['views']
            assert files[6].endswith('  '+str(sp))
            m,r,v=observe(p.with_suffix('.log'))
            m['input_sha256']=[x.split('  ')[0] for x in files]
            k=m['metrics']
            table.append([c,tag,m['worst']['max']['slack_ps'],m['worst']['min']['slack_ps'],
                          int(k['negative_max']),int(k['negative_min']),k['setup_in_ps'],k['hold_in_ps'],int(k['slew_violations'])])
            print(c,tag,table[-1][2:6])
            return m,r,v
        nominal,raw,z=case(c,db/'odb/6_final.spef')
        prev,archive,_=observe(old/(c+'.log'))
        assert raw==archive,(c,len(raw),len(archive),len(set(raw)^set(archive)))
        nominal['matched_prior_records']=len(raw)
        summary['nominal'][c]=nominal
        if not paired:continue
        control,u,a=case('control-'+c,db/'sensitivity/control.spef')
        candidate,v,b=case('candidate-'+c,db/'sensitivity/candidate.spef')
        assert a.keys()==b.keys()==z.keys()
        new={x.split()[-1] for x in v if x.startswith('NEG max ')}
        orig={x.split()[-1] for x in u if x.startswith('NEG max ')}
        delta={x:round(b[x]-a[x],5) for x in a}
        summary['sensitivity'][c]=dict(control=control,candidate=candidate,added=sorted(new-orig),removed=sorted(orig-new),
                maximum_abs_change_ps=max(map(abs,delta.values())),changed=sum(bool(v) for v in delta.values()),
                largest=[dict(path=k,delta_ps=delta[k],before=a[k],after=b[k]) for k in sorted(delta,key=lambda k:-abs(delta[k]))[:8]])
    note='기본 추출에서 세 코너의 경로 각 6,064개가 C3와 일치했습니다. 1 GHz에서 내부 홀드 위반 0건, FF 최소 +0.127287 ps. SS 내부 셋업 443개 미달, 최악 −440.77 ps. SS 입력 홀드 −186.1 ps, TT 입력 셋업 −117.4 ps.'
    assert summary['nominal']['SS']['metrics']['negative_max']==443
    assert all(r['metrics']['negative_min']==0 for r in summary['nominal'].values())
    if paired:
        fc=summary['sensitivity']['FF']
        fctrl,fnew=[fc[k]['worst']['min']['slack_ps'] for k in ('control','candidate')]
        sc=summary['sensitivity']['SS']['candidate']
        note+=f" 별도 비교 모델에서 FF 최소 내부 홀드는 {fctrl:+.6f} → {fnew:+.6f} ps, 수정 후 SS 내부 셋업 미달은 {int(sc['metrics']['negative_max'])}개입니다."
    else:note+=' 별도 비교 모델로 금속 길이 변화에 대한 민감도를 확인하고 있습니다.'
    summary['note_ko']=note
    dest.mkdir(exist_ok=True)
    with (dest/'timing.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow(['코너','측정','내부 셋업(ps)','내부 홀드(ps)','내부 셋업 미달','내부 홀드 미달','입력 셋업(ps)','입력 홀드(ps)','전이 시간 위반'])
        w.writerows(table)
    (dest/'timing.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n')
if __name__=='__main__':compare(*map(Path,sys.argv[1:5]),sys.argv[5]=='full')

