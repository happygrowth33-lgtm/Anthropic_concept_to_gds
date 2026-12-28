"""Build requirement decisions from the pinned design review and named evidence."""
from collections import defaultdict
import hashlib
import json
import xml.etree.ElementTree as ET
from .qualification import install as extension
from .capture import BASE, HERE, expand, reviews

# All listed tests must pass. A supporting run never overrides an open issue.
LINK = {
    '971': ('양단 단절 보고와 복구', ['link.link_lost/state='+str(v) for v in (10,9,12,0)] +
            ['func.link_error','func.partner_reset']),
    '995': ('Streaming·Format 6 협상', ['func.bring_up','func.no_answer','stream.no_answer','format6.no_answer']),
    '999': ('재훈련 중 세션 유지', ['link.retrain','func.retrain_any_time','func.retrain_and_losses']),
    '999_2': ('플릿 재전송과 순서 보존', ['func.damage_long','func.lost_flits','func.doubled_flits',
              'func.all_errors','func.repeat_lost','link.lost_flits']),
    '999_3': ('저전력 L1·L2', ['func.power_states']),
    '1004': ('독립 협상과 무응답 처리', ['func.sideband_losses','func.garbled_capabilities','func.no_answer','func.bring_up']),
    '1012': ('Link Capability 조회', []),
    '1014': ('플릿 헤더와 CRC', ['func.reference','func.every_bit','func.crc_strength']),
    '1064': ('기동 순서와 조기 요청', ['link.starts']),
    '1314': ('AXI 응답 귀속', ['link.equal_low_ids','link.same_id_in_order','link.page_in_single_writes','link.retrain']),
    '3357': ('채널별 흐름 제어', ['link.blocked_port'] +
             ['link.blocked_channel/stuck='+x+'_pm' for x in ('ar','r','aw','w','b')]),
    '3360': ('호스트 데이터 폭 변환', []),
    '3366.1': ('Sync 메시지', []), '3366.2': ('8비트 SYNC', []), '3366.3': ('9비트 USER', []),
    '3366.4': ('14비트 ID', []), '3366.5': ('Error 메시지', []),
}
EXPECTED = {'func':'a247def7','link':'6c2c1677','stream':'9ad787cf','format6':'65757548'}
R8 = [('minimax-m4',n,0.92,1) for n in (8000,32000,114400)] + [
    ('minimax-m4',294000,0.89,2), ('deepseek-v4.1-flash',8000,0.73,3),
    ('deepseek-v4.1-flash',114400,0.69,4)]
LIMITS = {'partial':'일부 경로만 확인', 'deferred':'미채택 옵션', 'absent':'기능 미구현', 'unknown':'구현 미확인'}
STATE = {'older':'입력 변경', 'no result':'결과 없음', 'no test':'시험 없음',
         'weak':'근거 부족','failed':'실패','blocked':'결함 미해결','gap':'필수 검증 미충족',
         'pass':'충족', 'deferred':'미채택', 'missing':'결과 누락', 'stale':'입력 불일치'}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load(path):
    return json.loads(path.read_text())


def get_chain(data):
    index = {(r['model'],r['context']):r for r in data['rows']}
    valid = (len(index)==len(data['rows']) and data['base']==BASE and
             data['sha256']=='fe5937ae26be2c0b2ae473a803df5df4b499bda34fbdce7f2d0f0fc955e761a2')
    for model,ctx,minimum,group in R8:
        row = index.get((model,ctx))
        value = row['use'] if row else None
        if not row:
            result = 'missing'
        elif not valid or row['link_gbs']!=192 or row['experts']!=(24 if model=='minimax-m4' else 96):
            result = 'stale'
        else:
            result = 'pass' if minimum<=value<=1 else 'failed'
        yield 'SOC.L28'+('~'+str(group) if group>1 else ''), ('chain',model+' · '+str(ctx),result,value,minimum)


def get_link(run, data):
    section = data['link_func' if run=='link' else 'func']
    inputs = {k:v for k,v in section.items() if k not in ('command','tests')}
    valid = inputs.get('rtl')=='a8f2e19f' and inputs.get('bench')==EXPECTED[run]
    if run=='link':
        valid &= inputs.get('rtl_link')=='ef501d90' and inputs.get('tb_link')=='69dff472'
    return inputs, {t:('stale' if not valid else 'pass' if v=='passed' else 'failed' if v=='failed' else 'missing')
                    for t,v in section['tests'].items()}


def all_required(probes):
    results = [p[2] for p in probes]
    if not results:
        return 'gap'
    return next((s for s in ('failed','stale','missing') if s in results),
                'pass' if all(s=='pass' for s in results) else 'gap')


def decide(impl, results):
    if 'blocked' in results:
        return 'blocked'
    if impl=='deferred':
        return 'deferred'
    if 'failed' in results:
        return 'failed'
    if impl in ('full','model') and results and all(x=='pass' for x in results):
        return 'pass'
    return 'gap'


def install(con,p,src,save_csv):
    sql = con.execute
    sources = load(HERE/'sources.json')
    assert p['sha']==BASE==sources['commit']
    con.executescript((HERE/'schema.sql').read_text())
    sql("INSERT INTO metadata VALUES('acceptance_version','V4')")
    sql("INSERT INTO metadata VALUES('criteria_sha256',?)",(digest(HERE/'criteria.txt'),))
    req = {r['id']:r for r in sql('SELECT * FROM requirements')}
    issue = {r['clause_id']:r for r in sql('SELECT * FROM hbf_issue')}
    clauses = {r['clause_id']:r for r in sql('SELECT * FROM hbf_clause ORDER BY spec_line,clause_id')}
    details = defaultdict(list)
    for row in sql("SELECT * FROM source_item WHERE mode='decomposed' ORDER BY rowid"):
        details[row['proposed_parent']].append(row)
    def register(key,path,command,inputs):
        sql('INSERT INTO acceptance_run VALUES(?,?,?,?,?)',
            (key, ('mapwork/ac/runs/'+path.name if path.parent==HERE/'runs' else 'generated/code/checks/'+path.name),
             digest(path),command,json.dumps(inputs,ensure_ascii=False)))
    extra_runs = extension.inputs(sql, register, digest)
    extra_commands = extension.cmd_overlay(extra_runs)
    probes = defaultdict(list)
    path = HERE/'runs/chain.json'
    chain = load(path)
    replay = 'python ontology/mapping/mapwork/ac/replay.py {} /tmp/ac-runs'
    register('chain',path,replay.format('chain'),{k:chain[k] for k in ('model','source','sha256')})
    for cond, pr in get_chain(chain):
        probes[cond].append(pr)
    runs = {}
    for key in EXPECTED:
        path = HERE/'runs'/(key+'.json')
        inputs,runs[key] = get_link(key,load(path))
        register(key,path,replay.format(key),inputs)
    tests = defaultdict(list)
    # Retain every applicable baseline result. Superseded digests remain in hbf_test.
    for row in sql("""SELECT DISTINCT clause_id,test_id,file,digest,command FROM hbf_test
                WHERE clause_state='tested' AND matches_inputs=1 AND result='passed' AND test_state='ok'
                ORDER BY clause_id,test_id,file,digest"""):
        cond,t,f,d,cmd = row
        tests[cond].append((t,f,d,cmd))
    folder = src/'code/checks'
    rerun = load(folder/'rerun.json')
    xml = folder/'write.xml'
    cases = list(ET.parse(xml).iter('testcase'))
    passed = {t.attrib['name'] for t in cases if not any(t.find(k) is not None for k in ('failure','error','skipped'))}
    assert (rerun['sha']==BASE and rerun['after']['sources']=='272892b6' and not rerun['after']['failed']
            and len(passed)==len(cases)==rerun['after']['passed']==46)
    register('write',xml,rerun['command'],{'sources':rerun['after']['sources']})
    changed = {r[0] for r in sql("SELECT object_id FROM local_change WHERE digest='272892b6' AND after IN ('tested','ok') AND command=?",(rerun['command'],))}
    for cond,t in sql('SELECT DISTINCT clause_id,test_id FROM hbf_test ORDER BY clause_id,test_id'):
        if cond in changed and t in changed:
            assert t.startswith('test/tb/hbf_wr/') and t.split('::')[1] in passed
            probes[cond].append(('write',t,'pass',None,None))
    link_results = defaultdict(list)
    for suffix,(_,names) in LINK.items():
        key = 'ucie/'+suffix
        cond = 'clause/ucie_'+suffix.split('.')[0]
        for name in names:
            kind,t = name.split('.',1)
            probes[key].append((kind,t,runs[kind].get(t,'missing'),None,None))
        link_results[cond].append(key)
    reviews_by_key = {k:info for k,*info in reviews()}
    assert set(reviews_by_key)==set(req)|{'ucie/'+k for k in LINK}
    rows = []
    for key,(impl,refs,notes,criterion) in reviews_by_key.items():
        trace = 'need/ucie' if key.startswith('ucie/') else key
        r = req[trace]
        domain = 'UCIe' if key!=trace else r['domain']
        anchors = []
        for ref in refs:
            path,n = expand(ref)
            line = sources['lines'][ref]
            assert line
            anchors.append([path,n,line])
            p['files'].setdefault(path, {})['exists'] = True
        assert impl!='full' or any(path.startswith(('rtl/','sw/')) for path,_,_ in anchors)
        title,source = r['title'],r['source']
        clause = item = None
        children = []
        def add(cond,text,prior,state,basis,pr=None,baseline=None):
            if cond in issue:
                fault = issue[cond]
                state = 'blocked'
                basis = fault['issue_id']+' · '+' / '.join(json.loads(fault['required_tests']))
            children.append(dict(id=cond,text=text,previous=prior,result=state,basis=basis,
                                 probes=pr or [],baseline=baseline or []))
        if domain=='UCIe':
            suffix = key.split('/')[1]
            title = LINK[suffix][0]
            clause = 'clause/ucie_'+suffix.split('.')[0]
            c = clauses[clause]
            source = 'HBF v0.7 · L'+str(c['spec_line'])
            if '.' in suffix:
                item = f'HBF07.p078.b{9+int(suffix.split(".")[1])}.s01'
                assert sql('SELECT 1 FROM source_anchor WHERE item_id=? AND clause_id=?',(item,clause)).fetchone()
                source += ' · '+item
            state = all_required(probes[key]) if impl=='full' else 'gap'
            basis = '지정한 어댑터·링크 시험과 해당 입력 확인' if state=='pass' else notes
            if impl=='full' and state!='pass':
                basis = STATE[state]+' · 지정된 시험 전부 필요'
            add(item or clause,c['statement'],c['current_state'],state,basis,probes[key])
        elif domain=='HBF':
            for cond,c in clauses.items():
                if c['requirement_id']!=key:
                    continue
                state = old = c['current_state']
                basis = c['warning'] or STATE.get(old,'')
                if cond in link_results:
                    keys = link_results[cond]
                    state = 'pass' if all(reviews_by_key[k][0]=='full' and all_required(probes[k])=='pass' for k in keys) else 'gap'
                    basis = 'UCIe 세부 판정 · '+', '.join(keys)
                elif cond in extra_commands:
                    probes[cond]=extra_commands[cond]
                    state=all_required(probes[cond])
                    basis='NAND 명령 RTL 재실행 · 0·4·8단 각 1개 시드'
                elif old=='tested':
                    state = 'pass' if tests[cond] else 'missing'
                    basis = '저장된 입력과 일치하는 시험' if tests[cond] else '입력 일치 근거 없음'
                elif cond in changed:
                    state = all_required(probes[cond])
                    basis = '쓰기 벤치 재실행 · 272892b6'
                add(cond,c['statement'],old,state,basis,probes[cond],tests[cond])
        else:
            for child in details[key]:
                cond = child['id']
                state = all_required(probes[cond])
                basis = r['gap']
                if key=='npu/R8':
                    basis = '체인 모델 · RTL 벤치 192 GB/s · 대체 블록 포함'
                if key=='npu/R3' and sql("SELECT count(*) FROM mapping_check WHERE outcome='blocked'").fetchone()[0]:
                    state = 'blocked'
                    basis = 'M4·V4.1 실행 테이블에 engine 설정 누락 · 두 축소 모델만 확인'
                add(cond,child['text'],r['evidence_state'],state,basis,probes[cond])
        states = [child['result'] for child in children]
        verdict = decide(impl,states)
        if verdict=='pass':
            why = {'HBF':'모든 등록 문장에 유효한 시험이 있습니다.', 'UCIe':'지정 시험 전체 통과 · 프로젝트 내부 연동 범위',
                   'NPU':'체인 모델의 6개 측정점 모두 하한 충족 · 전체 칩 성능 미판정'}[domain]
        elif verdict=='blocked':
            why = next(ch['basis'] for ch in children if ch['result']=='blocked')
        elif domain=='NPU':
            why = r['gap'] if key!='npu/R8' else '체인 모델의 여섯 측정점과 입력 확인 필요'
        elif impl in LIMITS:
            why = LIMITS[impl]+' · '+notes
        else:
            why = ' · '.join(STATE[x]+' '+str(states.count(x))+'건' for x in dict.fromkeys(states) if x!='pass') or '등록된 검증 조건 없음'
        sql('INSERT INTO acceptance_criterion VALUES(?,?,?,?,?,?,?,?,?,?,?,?,NULL)',
            (key,domain,trace,title,source,clause,item,criterion,notes,impl,verdict,why))
        for path,n,line in anchors:
            sql('INSERT INTO acceptance_source VALUES(?,?,?,?,?)',(key,path,n,line,sources['sha256'][path]))
        for ch in children:
            sql('INSERT INTO acceptance_item VALUES(?,?,?,?,?,?)',
                (key,ch['id'],ch['text'],ch['previous'],ch['result'],ch['basis']))
            for pr in ch['probes']:
                sql('INSERT INTO acceptance_probe VALUES(?,?,?,?,?,?,?)',(key,ch['id'],*pr))
        rows.append(dict(id=key,domain=domain,trace=trace,title=title,source=source,clause=clause,
                         criterion=criterion,observation=notes,impl=impl,verdict=verdict,why=why,
                         anchors=anchors,children=children))
    extra=extension.install(sql,p,src,save_csv,rows,sources,extra_runs,decide,all_required)
    summaries = [dict(x) for x in sql('SELECT * FROM acceptance_summary ORDER BY domain')]
    assert [x['total'] for x in summaries]==[50,44,23,38,28,17]
    assert [sum(len(r['children']) for r in rows if r['domain']==d) for d in ('HBF','NPU','UCIe')]==[326,79,17]
    assert not sql('PRAGMA foreign_key_check').fetchall()
    p['acceptance'] = dict(rows=rows,summary=summaries,states=STATE,extra=extra,
        runs={r['run_id']:dict(r) for r in sql('SELECT * FROM acceptance_run')},
        scopes=[dict(r) for r in sql('SELECT * FROM acceptance_scope ORDER BY domain,scope')])
    for name in ('criterion','summary','scope','source','item','probe','run'):
        data = sql('SELECT * FROM acceptance_'+name+' ORDER BY 1,2')
        save_csv('acceptance-'+name+'.csv',[col[0] for col in data.description],data)
    data = sql('SELECT * FROM acceptance_evidence ORDER BY 1,2,3,4,5,7,8,9')
    save_csv('acceptance-evidence.csv',[col[0] for col in data.description],data)
    p['acceptance']['related'] = {key:refs.split() for key,refs in
        sql('SELECT item_id,related_criteria FROM candidate_review ORDER BY item_id') if refs}
    data = sql('SELECT * FROM candidate_review ORDER BY item_id')
    save_csv('candidate-review.csv',[col[0] for col in data.description],data)
    con.commit()
    print('Acceptance',summaries)
