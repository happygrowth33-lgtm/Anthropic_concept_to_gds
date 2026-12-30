"""Check the live port ECO from the extracted graph and the retained M7 geometry."""
from pathlib import Path
from collections import Counter,defaultdict
import json,sys,gzip,re,shutil
import review
from review import measure,root,base

def check_def(a,b,plan):
    old,l,r,rails,sig,other=review.layout(a/'6_final.def',plan,False,29320)
    new,m,s,power,copy,rest=review.layout(b/'6_final.def',plan,True,29320)
    assert (sig,other)==(copy,rest)
    before=review.logic(a)
    current=review.logic(b)
    assert len(before)==15163 and len(current)==15182 and new.keys()==current.keys()-before.keys()
    for k in ('VDD','VSS'):
        assert 'PIN' in rails[k] and power[k]-rails[k]==new.keys() and not rails[k]-power[k]
    adds=Counter()
    vias=Counter()
    for w in plan:
        x,y=w['x'],w['y']
        name=w['name']
        net=w['net']
        short=w['new']
        via=w['taps_nm']
        assert old[w['old']]==('DECAPx10_ASAP7_75t_R',x,y,w['orient'])
        assert new[name]==('BUFx16f_ASAP7_75t_R',x,y,{'FS':'S','N':'FN'}[w['orient']])
        assert l[net]=={w['start'],'PIN/'+net}
        assert m[net]=={name+'/Y','PIN/'+net} and m[short]=={w['start'],name+'/A'}
        inv,pin=w['start'].split('/')
        typ,expr=before[inv]
        assert typ=='INVx1_ASAP7_75t_R' and pin=='Y' and expr.count('.Y('+net+')')==1
        before[inv]=(typ,expr.replace('.Y('+net+')','.Y('+short+')'))
        before[name]=('BUFx16f_ASAP7_75t_R',f'.A({short}),\n    .Y({net})')
        for k,col in [(net,'after'),(short,'before')]:
            assert Counter(s[k])==Counter(tuple(row) for row in w[col])
        assert Counter(p for p in s[net] if p[0]=='M7')==Counter(p for p in r[net] if p[0]=='M7')
        assert not any(p[0]=='M7' for p in s[short])
        cut=tuple(w['cut'])
        assert r[net].count(cut)==1
        remain=Counter(r[net])-Counter([cut])
        both=Counter(s[net]+s[short])
        assert remain<=both
        extra=both-remain
        n=int(cut[0][1])
        assert n in (4,6) and extra.total()==4*(n-1)
        assert Counter(p[4] for p in extra.elements() if p[3]=='via')==Counter({f'VIA{i}{i+1}':2 for i in range(1,n)})
        assert Counter(p[0] for p in extra.elements() if p[3]=='wire')==Counter({f'M{i}':2 for i in range(2,n+1)})
        for k,tip,y2 in [(short,x+1161,via[0]),(net,x+27,via[1])]:
            assert ('M1',str(tip),str(y2),'via','VIA12') in s[k] and y2-y in (45,81,117,153,189,225)
        adds[cut[0]]-=int(cut[4])-int(cut[1])
        for q in extra.elements():
            if q[3]=='wire':
                z=abs(int(q[4])-int(q[1]))+abs(int(q[5])-int(q[2]))
                assert z>0 and (q[1]==q[4] or q[2]==q[5])
                adds[q[0]]+=z
            else:vias[q[4]]+=1
    assert before==current
    assert sum(vias.values())==174
    return dict(components=358662,logic_instances=len(current),added_vias=dict(vias),delta_nm=dict(adds),
        unchanged_signals=29301,unchanged_signals_sha256=sig,unchanged_geometry_sha256=other,
        m7_ports_unchanged=19,checked_power_terminals=38)

def port_rc(path,targets):
    """A top-level *P output is the sink of a port net with one *I output source."""
    caps={}
    with path.open('rb') as f:
        header=set()
        for l in f:
            if l.strip()==b'*NAME_MAP':break
            header.add(l.strip())
        assert {b'*C_UNIT 1 PF',b'*R_UNIT 1 OHM',b'*DESIGN "npu_flash_end"'}<=header
        names={}
        for l in f:
            if l.startswith(b'*PORTS'):break
            if l.startswith(b'*'):
                k,value=l.strip().split(None,1)
                names[k]=value.decode()
        keys={k for k,v in names.items() if v in targets}
        assert len(keys)==len(targets)
        for l in f:
            if not l.startswith(b'*D_NET '):continue
            _,key,cap=l.split()
            if key not in keys:continue
            net=names[key]
            assert net not in caps and float(cap)>0
            edges=defaultdict(set)
            ports=[]
            drivers=[]
            for l in f:
                values=l.strip().split()
                if not values:continue
                tag=values[0]
                if tag==b'*END':break
                if tag in (b'*CONN',b'*CAP',b'*RES'):
                    phase=tag
                    continue
                if phase==b'*CONN':
                    assert values[2]==b'O'
                    if tag==b'*P':
                        assert values[1].decode()==net
                        ports.append(values[1])
                    else:
                        assert tag==b'*I'
                        inst,pin=values[1].split(b':')
                        assert names[inst]+'/'+pin.decode()==targets[net]
                        drivers.append(values[1])
                elif phase==b'*RES':
                    _,a,b,v=values
                    assert float(v)>=0
                    edges[a].add(b)
                    edges[b].add(a)
            assert len(ports)==len(drivers)==1
            queue=list(drivers)
            seen=set(queue)
            while queue:
                children=edges[queue.pop()]-seen
                queue.extend(children)
                seen.update(children)
            assert ports[0] in seen and set(edges)==seen,net
            caps[net]=round(1000*float(cap),6)
    assert caps.keys()==targets.keys()
    return caps

def verify(t,prior,folder,db,out):
    doc=json.loads((folder/'plan.json').read_text())
    plan=doc['plan']
    assert len(plan)==19 and not doc['skipped']
    assert Counter(r['cut'][0] for r in plan)=={'M4':4,'M6':15}
    for field in ('old','name','start','end','net','new'):assert len(set(w[field] for w in plan))==19
    ref=json.loads((root/'measured/adjusted/summary.json').read_text())
    src,dst=base(prior),base(t)
    assert not ref['approved'] and doc['parent_def_sha256']==ref['digests']['6_final.def']
    assert doc['log_sha256']==ref['corners']['TT']['log_sha256']
    for f in ('inputs','route.ok'):measure.verify(t/f)
    for f in ('archive.ok','route.ok','extract.ok','check.ok'):measure.verify(prior/f)
    for name,hashcode in ref['digests'].items():assert measure.sha(src/name)==hashcode
    assert measure.sha(dst/'6_final.sdc')==ref['digests']['6_final.sdc']
    assert all(measure.sha(root/'measured/port_sites'/k)==measure.sha(folder/k) for k in ('plan.json','sites.txt','wires.tsv'))
    db.mkdir(exist_ok=True,parents=True)
    def log(label):
        raw=(t/(label+'.log')).read_bytes()
        assert b'finished 0 peak' in raw and b'[ERROR' not in raw
        (db/(label.replace('/','_')+'.log.gz')).write_bytes(gzip.compress(raw,mtime=0))
        return raw.decode()
    text=log('insert_ports')
    assert 'PORT_PLACED 358662 19' in text and 'PORT_ROUTED 19' in text and text.count('STAGE_PORT ')==19
    rec=check_def(src,dst,plan)
    print('PORTS_PHYSICAL',rec['unchanged_signals'],rec['logic_instances'],rec['added_vias'],rec['delta_nm'],flush=True)
    rec.update(approved=False,exported_gds=False,extracted_nets=None,swaps=len(plan),
        parent_def_sha256=doc['parent_def_sha256'],corners={},regions={},digests={},
        scope='Output bus candidate. Full DRC, power, equivalence, timing and stream-out remain open.')
    for suffix in ('def','odb','v','sdc'):
        k='6_final.'+suffix
        rec['digests'][k]=measure.sha(dst/k)
    for group,n in [('south',11),('north',8)]:
        if not (t/(group+'.ok')).exists():continue
        measure.verify(t/'window.inputs')
        measure.verify(t/(group+'.ok'))
        text=log(group)
        assert f'PORT_BOX_DONE {group} 19' in text
        exam=re.search(rf'^WINDOW_PHYSICAL {group} 10000 (\d+) (\d+) {n} 29341$',text,re.M)
        assert exam
        box,size=re.search(rf'^PORT_DRC {group} ([\d ]+) (\d+)$',text,re.M).groups()
        raw=(dst/(group+'.drc')).read_bytes()
        markers=raw.count(b'violation type:')
        assert len(raw)==int(size) and (not raw or markers>0)
        x,y,u,v=map(int,box.split())
        assert sum(x+500<=r['x'] and r['x']+1188<=u-500 and y+500<=r['y'] and r['y']+270<=v-500 for r in plan)==n
        (db/(group+'.drc')).write_bytes(raw)
        rec['regions'][group]=dict(targets=n,halo_nm=10000,box_nm=[x,y,u,v],markers=markers,bytes=len(raw),
                                   removed_passive=int(exam[1]),retained_passive=int(exam[2]))
        print('PORTS_LOCAL',group,n,markers,flush=True)
    if len(rec['regions'])==2:measure.verify(t/'check.ok')
    if (t/'extract.ok').exists():
        measure.verify(t/'extract.ok')
        text=log('extract')
        assert 'Extract 29339 nets' in text and 'WEST_EXTRACTED' in text
        rec['digests']['6_final.spef']=measure.sha(dst/'6_final.spef')
        old=port_rc(src/'6_final.spef',{r['net']:r['start'] for r in plan})
        after=port_rc(dst/'6_final.spef',{r['net']:r['name']+'/Y' for r in plan})
        launch=measure.read_spef(dst/'6_final.spef',{r['new'] for r in plan},'npu_flash_end')
        changes=[]
        for p in plan:
            wire=launch[p['new']]
            assert wire['driver']==p['start'] and wire['loads']=={p['name']+'/A'}
            changes.append(dict(port=p['net'],buffer=p['name'],original_fF=old[p['net']],source_fF=wire['wire_fF'],
                                port_fF=after[p['net']]))
        rec['parasitics']=changes
        rec['extracted_nets']=29339
        print('PORTS_CONNECTED',len(changes),min(r['source_fF'] for r in changes),max(r['source_fF'] for r in changes),flush=True)
    focus={w['start'] for w in plan}
    rows=[]
    for c in ('TT','FF','SS'):
        if not (t/f'sta/{c}.ok').exists():continue
        data=measure.parent(t/'sta',c)
        text=log('sta/'+c)
        assert f'TRUNK_TIMING {c}' in text
        assert (t/f'sta/{c}.inputs').read_text().splitlines()[:5]==(prior/f'sta/{c}.inputs').read_text().splitlines()[:5]
        s=measure.stats(text,'npu_flash_end',c)
        data['metrics']=s
        assert measure.sha(prior/f'sta/{c}.log')==ref['corners'][c]['log_sha256']
        prev=review.fails((prior/f'sta/{c}.log').read_text())
        now=review.fails(text)
        assert len(prev)==ref['corners'][c]['metrics']['slew_violations'] and len(now)==s['slew_violations']
        solved=prev.keys()-now.keys()
        added=now.keys()-prev.keys()
        data['slew_change']=dict(previous=len(prev),cleared=len(solved),new=len(added),current=len(now),
                                 targeted_cleared=len(solved & focus),new_pins=sorted(added))
        rec['corners'][c]=data
        if c=='TT':
            assert focus==prev.keys()
            values=[]
            for p,r in zip(plan,rec['parasitics']):
                assert prev[p['start']]==p['slack']
                values.append([p['net'],p['start'],p['name'],p['cut'][0],p['x']/1000,p['y']/1000,
                    r['original_fF'],r['source_fF'],r['port_fF'],p['slack'],now.get(p['start'],'충족'),now.get(p['name']+'/A','충족')])
            measure.writecsv(out/'NPU-valid-ports-sites-KO.csv',['출력','기존 구동 핀','버퍼','배선층','X (µm)','Y (µm)',
                '원래 배선 (fF)','분할 후 인버터 배선 (fF)','출력 배선 (fF)','기존 전이 여유 (ps)','변경 후 전이 여유 (ps)','버퍼 입력 여유 (ps)'],values)
        row=[c,data['setup_ps'],data['hold_ps'],data['max']['all_negative'],data['min']['all_negative'],
             len(prev),len(solved),len(added),len(now),int(s['cap_violations']),s['setup_in_ps'],s['setup_out_ps']]
        rows.append(row)
        print('PORTS_STA',*row,flush=True)
    if rows:measure.writecsv(out/'NPU-valid-ports-KO.csv',['코너','내부 셋업 (ps)','내부 홀드 (ps)','셋업 미달','홀드 미달','기존 전이 위반','해소','신규','남은 전이 위반','부하 위반','입력 셋업 (ps)','출력 셋업 (ps)'],rows)
    if (t/'rules/TT.ok').exists():
        for k in ('ok','inputs'):measure.verify(t/f'rules/TT.{k}')
        text=log('rules/TT')
        assert 'COMMON_TT_DONE TT' in text
        s=measure.stats(text,'npu_flash_end','TT')
        for k in ['setup_reg_ps','hold_reg_wns_ps','slew_violations','cap_violations']:
            assert rec['corners']['TT']['metrics'][k]==s[k]
        rec['common_tt_pin_setup_ps']=s['setup_pins_rule_ps']
    (db/'summary.json').write_text(json.dumps(rec,indent=2)+'\n')

if __name__=='__main__':verify(*map(Path,sys.argv[1:]))
