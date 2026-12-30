"""Audit the single adapter bit ECO against its physical parent and timing logs."""
from pathlib import Path
import re,sys,shutil,json
from control_review import layout,read,spef,keep,record,negative,measure,base,logic

def audit(t,old,plan_dir,dest,out):
    for folder in [old,t]:
        for f in ['inputs','route.ok','check.ok','extract.ok']:measure.verify(folder/f)
    for f in ['adapter.ok','window.inputs']:measure.verify(t/f)
    src,dst=base(old),base(t)
    plan=read(plan_dir/'plan.json')
    assert plan['selected']==1 and plan['candidates']>0
    assert plan['def_sha256']==measure.sha(src/'6_final.def')
    assert plan['odb_sha256']==measure.sha(src/'6_final.odb')
    assert measure.sha(src/'6_final.sdc')==measure.sha(dst/'6_final.sdc')
    p,=plan['plan']
    key,net=p['name'],p['net']
    x,y,o,d=p['x'],p['y'],p['orient'],p['offset']
    assert net==r'pl_data\[1469\]' and d in (216,756)
    assert p['launch']=='u_adapter/pl_data[1469]' and p['load']=='u_link/pl_data[1469]'
    cell=key+'a';sink=key+'_sink'
    hb='HB1xp67_ASAP7_75t_R'
    small='DECAPx1_ASAP7_75t_R'
    large='DECAPx6_ASAP7_75t_R'
    prev={p['filler']:('DECAPx10_ASAP7_75t_R',x,y,o)}
    new={key+'l':(small if d==216 else large,x,y,o),cell:(hb,x+d,y,o),
         key+'r':(large if d==216 else small,x+d+216,y,o)}
    signals={net:({p['launch'],p['load']},p['original'])}
    updated={net:({p['launch'],cell+'/A'},p['source']),sink:({cell+'/Y',p['load']},p['sink'])}
    def length(wires):
        return sum(abs(int(w[4])-int(w[1]))+abs(int(w[5])-int(w[2])) for w in wires if w[3]=='wire')
    assert p['wire_delta_nm']==length(p['source'])+length(p['sink'])-length(p['original'])
    saved,power=layout(src,signals,prev,358797,29429)
    result,supplies=layout(dst,updated,new,358799,29430)
    assert saved==result
    for k in power:assert supplies[k]==(power[k]-prev.keys())|new.keys()
    a,b=logic(src),logic(dst)
    assert len(a)==15270 and len(b)==15271
    assert b.keys()-a.keys()=={cell} and {k for k,v in a.items() if b[k]!=v}=={'u_link'}
    norm=lambda s: re.sub(r'\s+','',s.replace('\\',''))
    assert b[cell][0]==hb and norm(b[cell][1])=='.A(pl_data[1469]),.Y('+sink+')'
    assert a['u_link'][0]==b['u_link'][0]
    newpins=norm(b['u_link'][1])
    restored,n=re.subn(r'(?<=[(,{])'+re.escape(sink)+r'(?=[),}])','pl_data[1469]',newpins)
    assert n==1 and restored==norm(a['u_link'][1])
    dest.mkdir(parents=True,exist_ok=True)
    for f in ['plan.json','wires.tsv','sites.txt']:shutil.copyfile(plan_dir/f,dest/f)
    log=keep(t,'insert_returns',dest)
    assert 'CHAIN_PLACED 358799 1' in log and 'CHAIN_ROUTED 1' in log and log.count('CHAIN_ROUTE ')==1
    log=keep(t,'adapter',dest)
    assert 'HOLD_BOX_DONE adapter 1' in log and 'HOLD_DRC adapter 424000 1245500 431000 1260000 0' in log
    assert not (dst/'adapter.drc').stat().st_size
    assert 'Extract 29428 nets' in keep(t,'extract',dest)
    before=spef(src,signals)[net]
    assert before['wire_fF']==plan['original_fF'] and before['driver']==p['launch'] and before['loads']=={p['load']}
    after=spef(dst,updated)
    for k,driver,load in [(net,p['launch'],cell+'/A'),(sink,cell+'/Y',p['load'])]:
        assert after[k]['driver']==driver and after[k]['loads']=={load}
        after[k]['loads']=sorted(after[k]['loads'])
    report=dict(parent_def=plan['def_sha256'],accepted=False,exported_at_measurement=False,components=358799,
                logic=len(b),extracted_nets=29428,unchanged_signals=29426,unchanged_sha256=saved,
                wire_delta_nm=p['wire_delta_nm'],original_fF=before['wire_fF'],parasitics=after,
                local_markers=0,box_nm=[424000,1245500,431000,1260000],corners={},
                digests={f.name:measure.sha(f) for f in [dst/('6_final.'+e) for e in ['v','odb','def','sdc','spef']]})
    print('ADAPTER_PHYSICAL',report['components'],report['logic'],report['extracted_nets'],report['unchanged_signals'],report['wire_delta_nm'],flush=True)
    rows=[]
    for c in ['SS','TT','FF']:
        if not (t/f'sta/{c}.ok').exists():continue
        result=record(t,old,'sta',c,dest)
        earlier=(old/f'sta/{c}.log').read_text()
        latest=(t/f'sta/{c}.log').read_text()
        def bad_slew(s):return {ln.split()[2] for ln in s.splitlines() if ln.startswith('OVER slew ')}
        result['added_setup']=sorted(negative(latest,'max').keys()-negative(earlier,'max').keys())
        result['cleared_setup']=sorted(negative(earlier,'max').keys()-negative(latest,'max').keys())
        result['added_slew']=sorted(bad_slew(latest)-bad_slew(earlier))
        result['cleared_slew']=sorted(bad_slew(earlier)-bad_slew(latest))
        m=result['metrics']
        assert len(bad_slew(latest))==m['slew_violations']
        report['corners'][c]=result
        rows.append([c,len(negative(earlier)),len(negative(latest)),result['hold_ps'],result['setup_ps'],
                     result['max']['all_negative'],int(m['slew_violations']),int(m['cap_violations']),
                     int(m['clock_slew_at_macros_ps']),len(result['added_setup']),len(result['added_slew'])])
    if (t/'rules/TT.ok').exists():
        for ext in ['ok','inputs']:measure.verify(t/('rules/TT.'+ext))
        rule=measure.stats(keep(t,'rules/TT',dest),'npu_flash_end','TT')
        assert all(rule[k]==report['corners']['TT']['metrics'][k] for k in ['setup_reg_ps','hold_reg_wns_ps','slew_violations','cap_violations'])
        report['common_tt_pin_setup_ps']=rule['setup_pins_rule_ps']
    if rows:measure.writecsv(out/'NPU-flash-adapter-KO.csv',
        ['코너','기존 홀드 위반','재배선 홀드 위반','내부 홀드 (ps)','내부 셋업 (ps)','내부 셋업 위반','전이 위반','부하 위반',
         '매크로 클록 전이 (ps)','신규 셋업 위반','신규 전이 위반'],rows)
    (dest/'summary.json').write_text(json.dumps(report,indent=2)+'\n')

if __name__=='__main__':audit(*map(Path,sys.argv[1:]))
