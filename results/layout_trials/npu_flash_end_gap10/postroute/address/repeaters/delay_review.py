"""Reconcile the 25 delay substitutions with both routed DEF files and extracted timing."""
from collections import Counter
import json,sys,gzip,re
from pathlib import Path
import review
from review import measure,root,base

def read(p):return json.loads(p.read_text())

def check_def(src,dst,plan):
    names=[{'old':p['cell'],'net':p['net']} for p in plan]
    a,t,shape,power,sig,other=review.layout(src/'6_final.def',names,False,29339)
    b,u,wire,supplies,left,right=review.layout(dst/'6_final.def',names,False,29339)
    assert t==u and power==supplies and (sig,other)==(left,right)
    before=review.logic(src)
    after=review.logic(dst)
    assert before.keys()==after.keys() and len(before)==15182
    assert {x for x in before if before[x]!=after[x]}==a.keys()==b.keys()
    # Existing cells use DEF SPECIALNETS wildcards. The plain NETS section
    # lists only a subset of the power pins, such as newly inserted repeaters.
    # insert_hold.tcl also checks the actual A/Y/VDD/VSS nets at every swap.
    for loc in (src,dst):
        wild=set()
        with (loc/'6_final.def').open('rb') as stream:
            for line in stream:
                if line.startswith(b'SPECIALNETS '):break
            for line in stream:
                if line.startswith(b'END SPECIALNETS'):break
                for rail,kind in [('VSS','GROUND'),('VDD','POWER')]:
                    if line.startswith(f'    - {rail} ( PIN {rail} ) ( * {rail} ) + USE {kind}'.encode()):
                        wild.add(rail)
        assert wild=={'VDD','VSS'}
    moved=Counter()
    length=0
    for p in plan:
        i=p['cell'];n=p['net']
        assert a[i]==(p['old'],p['x'],p['y'],p['orient'])
        assert b[i]==(p['alternate'],*a[i][1:])
        assert before[i][0]==p['old'] and after[i]==(p['alternate'],before[i][1])
        assert p['old']=='BUFx2_ASAP7_75t_R' and p['alternate']=='HB2xp67_ASAP7_75t_R'
        assert i+'/Y' in t[n] and f'.Y({n})' in after[i][1]
        for observed,expected in [(shape[n],p['before']),(wire[n],p['after'])]:
            assert Counter(observed)==Counter(map(tuple,expected)),(n,observed,expected)
        via=lambda x:('M1',str(x),str(p['via_y']),'via','VIA12')
        assert shape[n].count(via(p['from_x']))==1 and wire[n].count(via(p['to_x']))==1
        assert Counter(shape[n])-Counter(wire[n]) and via(p['from_x']) not in wire[n]
        for seq,sign in [(shape[n],-1),(wire[n],1)]:
            for row in seq:
                if row[3]=='wire':
                    length+=sign*(abs(int(row[1])-int(row[4]))+abs(int(row[2])-int(row[5])))
        moved[p['to_x']-p['from_x']]+=1
    assert sum(moved.values())==25
    return dict(components=358662,logic_instances=len(after),rewired=25,unchanged_signals=29314,
                unchanged_signals_sha256=sig,unchanged_geometry_sha256=other,terminal_sets_unchanged=True,
                specialnet_power_wildcards=sorted(wild),odb_checked_terminals=["A","Y","VDD","VSS"],
                via_displacements_nm=dict(moved),total_wire_delta_nm=length)

def inspect(t,prior,folder,out):
    doc=read(folder/'plan.json')
    plan=doc['plan']
    assert len(plan)==25 and len({p['net'] for p in plan})==len({p['cell'] for p in plan})==25
    ref=read(root/'measured/ports/summary.json')
    screen=read(root/'measured/hold_taps/hold_trial.json')
    dest=root/'measured/delay25'
    dest.mkdir(parents=True,exist_ok=True)
    for f in ('plan.json','sites.txt','wires.tsv'):
        assert measure.sha(folder/f)==measure.sha(root/'measured/hold_taps'/f)
    for f in ['inputs','route.ok']:measure.verify(t/f)
    for script in ['insert_hold.tcl','hold_window.tcl']:
        assert any(line.startswith(measure.sha(Path(__file__).parent/script)+' ') and line.endswith('/'+script)
                   for line in (t/'inputs').read_text().splitlines())
    for f in ['archive.ok','route.ok','extract.ok','check.ok']:measure.verify(prior/f)
    def log(stem):
        data=(t/(stem+'.log')).read_bytes()
        assert b'finished 0 peak' in data and b'[ERROR' not in data
        (dest/(stem.replace('/','_')+'.log.gz')).write_bytes(gzip.compress(data,mtime=0))
        return data.decode()
    src,dst=base(prior),base(t)
    assert measure.sha(src/'6_final.def')==doc['def_sha256']==ref['digests']['6_final.def']==screen['original_def']
    assert measure.sha(src/'6_final.sdc')==measure.sha(dst/'6_final.sdc')
    raw=log('insert_hold')
    assert 'HOLD_PLACED 358662 25' in raw and 'HOLD_ROUTED 25' in raw
    assert {tuple(s.split()[1:3]) for s in raw.splitlines() if s.startswith('HOLD_SWAP ')}=={(r['cell'],r['net']) for r in plan}
    rec=check_def(src,dst,plan)
    rec.update(approved=False,exported_gds=False,extracted_nets=None,parent_def_sha256=doc['def_sha256'],
               regions={},corners={},digests={p.name:measure.sha(p) for p in (dst/('6_final.'+ext) for ext in ('def','odb','v','sdc'))})
    print('PHYSICAL_HOLD',rec['unchanged_signals'],rec['via_displacements_nm'],rec['total_wire_delta_nm'],flush=True)
    for name,count in [('west',6),('east',19)]:
        if not (t/(name+'.ok')).exists():continue
        measure.verify(t/'window.inputs')
        measure.verify(t/(name+'.ok'))
        raw=log(name)
        assert f'HOLD_BOX_DONE {name} 25' in raw
        assert re.search(rf'^WINDOW_PHYSICAL {name} 10000 \d+ \d+ {count} 29341$',raw,re.M)
        region,num=re.search(rf'^HOLD_DRC {name} ([\d ]+) (\d+)$',raw,re.M).groups()
        x,y,u,v=map(int,region.split())
        assert sum(x+500<=r['x'] and r['x']+270<=u-500 and y+500<=r['y'] and r['y']+270<=v-500 for r in plan)==count
        marks=(dst/(name+'.drc')).read_bytes()
        n=marks.count(b'violation type:')
        assert len(marks)==int(num) and (n>0 or not marks)
        (dest/(name+'.drc')).write_bytes(marks)
        rec['regions'][name]=dict(box_nm=[x,y,u,v],targets=count,markers=n,bytes=len(marks))
        print('HOLD_LOCAL',name,count,n,flush=True)
    if (t/'extract.ok').exists():
        for f in ['check.ok','extract.ok']:measure.verify(t/f)
        assert len(rec['regions'])==2 and not sum(q['markers'] for q in rec['regions'].values())
        raw=log('extract')
        assert 'Extract 29339 nets' in raw and 'WEST_EXTRACTED' in raw
        rec['digests']['6_final.spef']=measure.sha(dst/'6_final.spef')
        rec['extracted_nets']=29339
        rc=[measure.read_spef(location/'6_final.spef',{r['net'] for r in plan},'npu_flash_end') for location in [src,dst]]
        changed=[]
        for r in plan:
            old,new=[values[r['net']] for values in rc]
            assert old['driver']==new['driver']==r['cell']+'/Y'
            assert old['loads']==new['loads'] and len(new['loads'])==1
            changed.append(dict(cell=r['cell'],net=r['net'],old_fF=old['wire_fF'],new_fF=new['wire_fF']))
        rec['parasitics']=changed
        print('HOLD_EXTRACTED',len(changed),flush=True)
    rows=[]
    for c in ['TT','FF','SS']:
        if not (t/f'sta/{c}.ok').exists():continue
        data=measure.parent(t/'sta',c)
        actual=log('sta/'+c)
        old=(prior/f'sta/{c}.log').read_text()
        assert measure.sha(prior/f'sta/{c}.log')==ref['corners'][c]['log_sha256']
        assert f'TRUNK_TIMING {c}' in actual and rec['extracted_nets']==29339
        assert (t/f'sta/{c}.inputs').read_text().splitlines()[:5]==(prior/f'sta/{c}.inputs').read_text().splitlines()[:5]
        m=measure.stats(actual,'npu_flash_end',c)
        def negatives(txt):return {e:float(w) for w,e in re.findall(r'^NEG min ([-.\d]+) \S+ (\S+)$',txt,re.M)}
        a,b=negatives(old),negatives(actual)
        assert len(a)==ref['corners'][c]['min']['all_negative'] and len(b)==data['min']['all_negative']
        data.update(metrics=m,hold_removed=sorted(a.keys()-b.keys()),hold_new=sorted(b.keys()-a.keys()),estimate=screen['corners'][c]['after'])
        rec['corners'][c]=data
        rows.append([c,len(a),data['estimate'],len(b),len(data['hold_removed']),len(data['hold_new']),data['hold_ps'],data['setup_ps'],
                     data['max']['all_negative'],int(m['slew_violations']),int(m['cap_violations'])])
        print('HOLD_STA',*rows[-1],flush=True)
    if rows:measure.writecsv(out/'NPU-flash-delay25-KO.csv',['코너','교체 전 홀드 위반','가상 교체 추정','실배선 홀드 위반','해소','신규','내부 홀드 (ps)','내부 셋업 (ps)','셋업 위반','전이 위반','부하 위반'],rows)
    if (t/'rules/TT.ok').exists():
        for ext in ['ok','inputs']:measure.verify(t/f'rules/TT.{ext}')
        raw=log('rules/TT')
        assert 'COMMON_TT_DONE TT' in raw
        vals=measure.stats(raw,'npu_flash_end','TT')
        for name in ['setup_reg_ps','hold_reg_wns_ps','slew_violations','cap_violations']:
            assert vals[name]==rec['corners']['TT']['metrics'][name]
        rec['common_tt_pin_setup_ps']=vals['setup_pins_rule_ps']
    (dest/'summary.json').write_text(json.dumps(rec,indent=2)+'\n')

if __name__=='__main__':inspect(*map(Path,sys.argv[1:]))
