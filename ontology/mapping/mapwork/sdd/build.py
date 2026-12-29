"""Allocate established evaluations once. Keep R/W/E checkpoints and PnR as evidence."""
from pathlib import Path
from collections import defaultdict
import json
from ac.capture import BASE
from ac.evaluate import digest, STATE
from .capture import HERE, records

FLOWS={'R':'Read','W':'Write','E':'Erase','A':'Secure Erase'}
# Only manually reviewed containment links are allowed for nested RTL.
WRAPPERS={
 'hbf_wr_in':'hbf_wr_ctl','hbf_wr_ans':'hbf_wr_ctl','hbf_wr_ld':'hbf_dat','hbf_wr_pln':'hbf_dat',
 'hbf_rd_plane':'hbf_rd_core','hbf_rd_sense':'hbf_rd_core',
 'hbf_blk_eng':'hbf_blk','hbf_blk_look':'hbf_blk','hbf_blk_rdc':'hbf_blk',
 'hbf_csr':'hbf_mgt','hbf_csr_regs':'hbf_mgt','hbf_csr_job':'hbf_mgt',
 'hbf_log':'hbf_mgt','hbf_therm':'hbf_mgt','hbf_aon':'hbf_die_aon',
 'ucie_adapter_lsm':'ucie_adapter_wrap','ucie_adapter_rx':'ucie_adapter_wrap',
 'ucie_adapter_tx':'ucie_adapter_wrap',
}
EXPORTS=('sdd_path','sdd_summary','sdd_checks','sdd_operation_trace','sdd_operation_path','sdd_pnr','sdd_impact')
LABELS={'full':'경로 확인','partial':'일부 구현','model':'모델 전용','unknown':'미확인',
        'absent':'미구현','deferred':'미채택'}


def action(row,plan):
    state,impl=row['verification_state'],row['implementation_state']
    if state=='blocked':
        return '차단 해소',row['decision_reason']+' 해소 후 관련 조건을 다시 판정한다.'
    if impl=='deferred':
        return '범위 결정','옵션 채택 여부와 해당 명령의 거절 동작을 분리해 결정한다.'
    if impl=='model':
        return '모델 검토','모델의 입력과 적용 범위를 검토한다. 하드웨어 승인에는 별도 시험이 필요하다.'
    if state=='pass':
        return '판정 검토','시험 형상과 적용 범위를 검토하고 승인 책임자의 결정을 기록한다.'
    if impl=='unknown':
        return '근거 확보',plan
    if impl=='absent':
        return '설계 할당','기능 채택과 담당 IP를 확정하고 설계 계약을 작성한다. '+row['observation']
    if impl=='partial':
        return '구현 보완',row['observation']+' 보완 후 지정 조건을 재검증한다.'
    return '재검증',row['decision_reason']+' · '+plan


def install(con,p,save_csv):
    sql=con.execute
    con.executescript((HERE/'schema.sql').read_text())
    meta=json.loads((HERE/'evidence.json').read_text())
    assert meta['commit']==BASE==p['sha']
    sql("INSERT INTO metadata VALUES('sdd_version','V5')")
    for name in ('inputs.psv','architecture.psv','soc.psv','subsystem.psv','operations.psv','evidence.json'):
        sql('INSERT INTO metadata VALUES(?,?)',('sdd_sha256/'+name,digest(HERE/name)))
    for key,title,intent,refs in records('architecture'):
        sql('INSERT INTO sdd_ard VALUES(?,?,?,NULL)',(key,title,intent))
        for ref in refs.split():
            sql('INSERT INTO sdd_ard_basis VALUES(?,?,?)',(key,ref,meta['object_lines'][ref]))
    for name,state,note,ref,parents in records('inputs'):
        sql('INSERT INTO sdd_input VALUES(?,?,?,?,?)',(name,state,note,ref,meta['control'][ref]))
        assert (parents=='-')==(state=='outside')
        if parents!='-':
            for a in parents.split():
                sql('INSERT INTO sdd_input_ard VALUES(?,?)',(name,'ARD-'+a))
    for key,parent,title,text,refs in records('soc'):
        sql('INSERT INTO sdd_soc VALUES(?,?,?,?,NULL)',(key,parent,title,text))
        for ref in refs.split():
            sql('INSERT INTO sdd_soc_basis VALUES(?,?)',(key,ref))
    for code,soc,title,text,target,primary,shared in records('subsystem'):
        key='SS-'+code
        sql('INSERT INTO sdd_subsystem VALUES(?,?,?,?,?,NULL)',(key,'SOC-'+soc,title,text,target))
        for role,links in [('primary',primary),('shared',shared)]:
            for ip in links.split():
                if ip!='-':
                    sql('INSERT INTO sdd_allocation VALUES(?,?,?)',(key,ip,role))
    for r in sql("""SELECT q.*,s.title AS team FROM requirement_register q JOIN sdd_allocation l
                    USING(criterion_id) JOIN sdd_subsystem s USING(subsystem_id) WHERE l.role='primary'
                    ORDER BY q.criterion_id"""):
        plan=r['verification_method'] or r['criterion']
        sql('INSERT INTO sdd_work VALUES(?,?,?,?,?,NULL)',
            (r['criterion_id'],r['proposed_owner'] or r['team'],*action(r,plan),plan))
    for step,stage,ip,cond,check,source in records('operations'):
        f=n=line=sha=None
        if source!='-':
            f,num=source.split(':')
            n=int(num)
            line=meta['control'][source]
            sha=meta['sha256'][f]
        sql('INSERT INTO sdd_step VALUES(?,?,?,?,?,?,?,?,?,?)',
            (step,FLOWS[step[0]],stage,ip,cond,check,f,n,line,sha))
    for block,values in meta['layouts'].items():
        sql('INSERT INTO sdd_layout VALUES(?,?,?,?,?,?,?)',(block,*values))
    for ip,path in sql("""SELECT a.criterion_id,r.path FROM acceptance_criterion a JOIN
         (SELECT criterion_id,path FROM acceptance_source UNION SELECT criterion_id,control_path FROM sdd_step) r
         USING(criterion_id) WHERE r.path LIKE 'rtl/%.sv' AND a.implementation_state IN ('full','partial')
         ORDER BY 1,2"""):
        mod=Path(path).stem
        block=WRAPPERS.get(mod,mod)
        if block in meta['layouts']:
            sql('INSERT INTO sdd_layout_link VALUES(?,?,?,?)',(ip,path,block,'block' if block==mod else 'enclosing'))
    def rows(query):
        return [dict(x) for x in sql(query)]
    def table(name):
        return rows('SELECT * FROM '+name+' ORDER BY 1,2')
    def keyed(name,key):
        return {r[key]:r for r in table(name)}
    def group(query,key):
        result=defaultdict(list)
        for r in rows(query):
            result[r.pop(key)].append(r)
        return dict(result)
    base=group("""SELECT b.ard_id,b.object_id,b.line_number,o.name,o.type FROM sdd_ard_basis b
                  JOIN object o ON o.id=b.object_id ORDER BY b.rowid""",'ard_id')
    refs=group("""SELECT b.soc_id,i.id,i.source,i.locator,i.page,i.text,i.disposition FROM sdd_soc_basis b
                  JOIN source_item i ON i.id=b.source_id ORDER BY b.rowid""",'soc_id')
    checks=group('SELECT * FROM sdd_proof ORDER BY 1,2,3,4,5,8,9','criterion_id')
    # One entry per criterion. Reuse the existing dashboard for criterion text, source and evidence.
    links=defaultdict(list)
    for ss,ip,role in sql("SELECT * FROM sdd_allocation ORDER BY role, rowid"):
        links[ip].append(ss)
    assert set(links)=={r['id'] for r in p['acceptance']['rows']}
    assert not sql("SELECT 1 FROM acceptance_criterion WHERE criterion_id NOT IN (SELECT ip_id FROM sdd_ip)").fetchone()
    assert not sql("SELECT 1 FROM sdd_step t JOIN acceptance_item i USING(criterion_id,condition_id) WHERE i.result='pass' AND NOT EXISTS (SELECT 1 FROM sdd_proof p WHERE p.criterion_id=t.criterion_id AND p.condition_id=t.condition_id AND p.outcome='pass')").fetchone()
    p['sdd']=dict(ard=keyed('sdd_ard','ard_id'),soc=keyed('sdd_soc','soc_id'),
        sub=keyed('sdd_subsystem','subsystem_id'),links=links,base=base,refs=refs,
        work=keyed('sdd_work','criterion_id'),proof=checks,stats=keyed('sdd_summary','node_id'),
        issues=group('SELECT * FROM sdd_issue ORDER BY 1,2','criterion_id'),
        layouts=group('SELECT * FROM sdd_pnr ORDER BY 1,2','ip_id'),
        inputs=rows('SELECT * FROM sdd_input ORDER BY rowid'),
        flows=FLOWS,steps=rows('SELECT t.*,p.subsystem_id FROM sdd_step t JOIN sdd_operation_path p USING(step_id) ORDER BY t.rowid'))
    for name in EXPORTS:
        order={'sdd_impact':'1,2,3','sdd_checks':'1,2,6,7,8,11,12','sdd_path':'1,4,7,12'}.get(name,'1,2,3,4')
        cur=sql('SELECT * FROM '+name+' ORDER BY '+order)
        save_csv(name.replace('_','-')+'.csv',[x[0] for x in cur.description],cur)
    def loc(path,n):
        return p['repo']+'/blob/'+BASE+'/'+path+'#L'+str(n)
    def join(values):
        return ' | '.join(dict.fromkeys(values))

    review=[]
    for r in sql("SELECT * FROM sdd_path WHERE role='primary' ORDER BY ard_id,soc_id,subsystem_id,ip_id"):
        key=r['ip_id']
        code=[loc(path,n) for path,n in sql('SELECT path,line_number FROM acceptance_source WHERE criterion_id=? ORDER BY 1,2',(key,))]
        proof=checks.get(key,[])
        review.append([r['ard_id'],r['intent'],r['soc_id'],r['soc_requirement'],r['subsystem_id'],
                       r['subsystem_requirement'],key,r['title'],r['requirement'],r['planned_target'],
                       ' '.join(links[key][1:]),r['proposed_owner'],r['source_ref'],
                       ' '.join(i['id'] for i in refs[r['soc_id']]),LABELS[r['implementation_state']],
                       ' | '.join(code),r['verification_plan'],STATE[r['verification_state']],
                       r['decision_reason'],' | '.join(dict.fromkeys(v['run_id']+'/'+v['test_id'] for v in proof)),
                       ' | '.join(dict.fromkeys(x['block']+' · '+x['stage'] for x in p['sdd']['layouts'].get(key,[]))),
                       r['activity'],r['next_action'],r['approval'],BASE])
    save_csv('sdd-review.csv',['ARD ID','제품 목표 초안','SoC ID','SoC Spec (Requirement)','Subsystem ID',
        'Subsystem Requirement','IP 요구사항 ID','항목','IP Requirement · 합격 기준','할당 대상 제안','공유 Subsystem',
        '담당 제안','IP 근거','SoC 원문 ID','구현','구현·검토 위치','검증 계획','검증 판정','판정 근거','참고 시험',
        '관련 블록 PnR','후속 업무 제안','조치','공식 승인','설계 커밋'],review)
    operations=[]
    url=p['repo']+'/blob/'+BASE+'/'
    for t in p['sdd']['steps']:
        ip=t['criterion_id']
        path=sql("SELECT * FROM sdd_path WHERE ip_id=? AND subsystem_id=?",(ip,t['subsystem_id'])).fetchone()
        ch=sql("SELECT * FROM acceptance_item WHERE criterion_id=? AND condition_id=?",(ip,t['condition_id'])).fetchone()
        evidence=[r for r in checks.get(ip,[]) if r['condition_id']==t['condition_id']]
        code=[loc(f,n) for f,n in sql('SELECT path,line_number FROM acceptance_source WHERE criterion_id=? ORDER BY 1,2',(ip,))]
        if t['control_path']:
            code.insert(0,loc(t['control_path'],t['line_number']))
        sources=[x['source']+'#page='+str(x['page']) if x['page'] else url+x['source']+'#L'+x['locator'].split('.')[0][1:]
                 for x in refs[path['soc_id']]]
        operations.append([t['operation'],t['step_id'],t['stage'],path['ard_id'],path['intent'],path['soc_id'],
            path['soc_requirement'],join(sources),path['subsystem_id'],path['subsystem_requirement'],ip,
            path['title'],path['requirement'],t['check_text'],ch['condition_id'],ch['statement'],
            join(code),STATE[ch['result']],ch['basis'],join(v['scope']+' · '+v['run_id']+' · '+v['test_id']+' · '+v['outcome'] for v in evidence),
            join(v['path'] for v in evidence),join(v['command'] for v in evidence if v['command']),
            LABELS[path['implementation_state']],STATE[path['verification_state']],
            join(x['block']+' · '+x['stage'] for x in p['sdd']['layouts'].get(ip,[])),
            path['proposed_owner'],path['activity'],path['next_action'],path['approval'],BASE])
    save_csv('sdd-operations.csv',['동작','ID','확인 지점','ARD','제품 목표 초안','SoC ID','SoC Spec (Requirement)',
        'SoC 근거','Subsystem ID','Subsystem Requirement','IP ID','IP 항목','IP Requirement','조건 설명','조건 ID',
        '세부 조건·검증법','구현·검토 위치','조건 판정','조건 근거','참고 시험','결과 파일','재현 명령','구현','IP 검증',
        '관련 블록 PnR','담당 제안','후속 업무','조치 제안','공식 승인','설계 커밋'],operations)
    con.commit()
