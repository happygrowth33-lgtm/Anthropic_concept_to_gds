"""Expand the pinned review. No whole-parent verdict or model-only observation is inherited."""
import csv
import json
from collections import Counter
from ..capture import HERE, BASE, expand
from .catalogue import items, ORIGIN, FILE
from .replay import EXPECTED, MEDIA, TREES, cmd
from .shift import reference

DIR=FILE.parent


def inputs(sql,register,digest):
    path=HERE/'runs/storage.json'
    data=json.loads(path.read_text())
    assert data['base']==BASE and data['trees']==TREES
    assert data['vertical_sha256']==digest(DIR/'vertical.py')
    runs=data['runs']
    assert runs.keys()==EXPECTED.keys()
    for name,run in runs.items():
        tests=run['tests']
        assert run['command']==cmd(name) and len(tests)==EXPECTED[name]
        assert run['scope']==('model' if name in MEDIA else 'rtl')
        meta=dict(suite=name,scope=run['scope'],commit=BASE,seed=1)
        if name=='vertical':
            meta['bench_sha256']=data['vertical_sha256']
        register(name,path,run['command'],meta)
        sql("INSERT INTO qualification_run VALUES(?,?,?,?)",
            (name,run['scope'],sum(v=='pass' for v in tests.values()),json.dumps(tests)))
    sql("INSERT INTO metadata VALUES('qualification_sha256',?)",(digest(FILE),))
    return runs


def probes_for(runs,check):
    name,test=check.split('.',1)
    for run in (('cmd0','cmd','cmd8') if name=='all' else (name,)):
        yield (run,test,runs[run]['tests'].get(test,'missing'),None,None)


def cmd_overlay(runs):
    # Only the two exact, re-executed test sets in hbf_test. Do not refresh the whole suite.
    return {'clause/nand_cmd_694':list(probes_for(runs,'all.traffic')),
            'clause/nand_cmd_698_3':list(probes_for(runs,'all.reads_first'))+list(probes_for(runs,'all.never_shut_out'))}


def test_level(probes,runs,all_required):
    state=all_required(probes)
    if state=='pass' and any(runs[pr[0]]['scope']=='model' for pr in probes):
        return 'gap','매체 동작 모델에서만 확인 · 제품 검증 필요'
    return state,('지정 RTL 벤치 통과' if state=='pass' else '필수 시험 미충족')


def install(sql,p,src,save_csv,rows,sources,runs,decide,all_required):
    previous={ch['id']:(r['id'],ch) for r in rows if r['domain']=='HBF' for ch in r['children']}
    originals={r['id']:r for r in sql('SELECT * FROM source_item')}
    with (src/'requirements.csv').open(encoding='utf-8-sig',newline='') as fp:
        header,*records=csv.reader(fp)

    def trace(row,origin,caption,url):
        key=row['id']
        locations=' | '.join(f'{path}:{n}' for path,n,_ in row['anchors'])
        tests=' | '.join(dict.fromkeys(pr[0]+'.'+pr[1] for c in row['children'] for pr in c['probes']))
        direct=' | '.join(c['id'] for c in row['children'] if c['baseline'])
        sql('INSERT INTO trace VALUES(?,?,?,?,?,?,?,?,?,?,?,NULL)',
            (key,row['domain'],row['title'],caption,row['source'],row['criterion'],row['verdict'],
             None,row['observation'],row['why'],origin))
        records.append([key,row['domain'],row['title'],row['source'],row['criterion'],origin,'',row['verdict'],
                        row['observation'],locations,' | '.join(x for x in (tests,direct) if x),
                        'acceptance-evidence.csv' if tests or direct else '',row['why'],'',url])

    def link(path,n):
        return p['repo']+'/blob/'+BASE+'/'+path+'#L'+str(n)

    for row in rows:
        if row['domain']=='UCIe':
            trace(row,'HBF 링크 세부 조건',row['clause'],p['inv']['hbf']+'#page='+str(p['inv']['linepg'][row['clause']]))
    for item in items():
        r=item.copy()
        key,impl=r['id'],r['impl']
        anchors=[]
        for ref in r.pop('locations'):
            path,n=expand(ref)
            line=sources['lines'][ref]
            assert line
            anchors.append([path,n,line])
            p['files'].setdefault(path,{})['exists']=True
        assert impl!='full' or any(path.startswith(('rtl/','sw/')) for path,_,_ in anchors)
        citations=[]
        for ref in r.pop('refs'):
            if ':' in ref:
                path,n=expand(ref)
                citations.append(dict(ref=ref,text=sources['lines'][ref],state='git',url=link(path,n)))
            else:
                raw=originals[ref]
                url=raw['source']+'#page='+str(raw['page']) if raw['page'] else link(raw['source'],raw['locator'].split('.')[0][1:])
                citations.append(dict(ref=ref,text=raw['text'],state=raw['disposition'],url=url))
        assert all(c['text'] for c in citations),key
        children=[]
        reuse={}
        checks=r.pop('checks')
        for check in checks:
            if check.startswith('cl.'):
                cond='clause/'+check[3:]
                oldkey,old=previous[cond]
                # Only an explicitly named, checked predicate can be reused.
                children.append(dict(old,basis='문장별 근거 · '+oldkey+' · '+old['basis']))
                reuse[cond]=oldkey
            else:
                pr=list(probes_for(runs,check))
                result,basis=test_level(pr,runs,all_required)
                children.append(dict(id=check,text=r['method'],previous='new',result=result,
                                     basis=basis,probes=pr,baseline=[]))
        if not checks or (impl!='full' and all(c['result']=='pass' for c in children)):
            children.append(dict(id=key+'/required',text=r['method'],previous='new',result='gap',
                                 basis=r['observation'],probes=[],baseline=[]))
        verdict=decide(impl,[c['result'] for c in children])
        if verdict=='blocked':
            reason=next(c['basis'] for c in children if c['result']=='blocked')
        elif verdict=='pass':
            reason='지정한 세부 조건 충족 · '+r['family']
        elif any(c['result'] in ('failed','missing','stale') for c in children):
            reason='시험 실패 또는 근거 누락 · '+r['method']
        else:
            reason=r['observation']
        r.update(trace=key,anchors=anchors,source=' · '.join(c['ref'] for c in citations),clause=None,
                 citations=citations,children=children,verdict=verdict,why=reason)
        trace(r,ORIGIN[r['origin']],r['family'],citations[0]['url'])
        sql('INSERT INTO acceptance_criterion VALUES(?,?,?,?,?,NULL,?,?,?,?,?,?,NULL)',
            (key,r['domain'],key,r['title'],r['source'],next((c['ref'] for c in citations if c['state']!='git'),None),
             r['criterion'],r['observation'],impl,verdict,reason))
        sql('INSERT INTO qualification VALUES(?,?,?,?,?,?)',
            (key,r['family'],r['origin'],r['owner'],r['priority'],r['method']))
        for parent in r['parents']:
            sql('INSERT INTO qualification_parent VALUES(?,?)',(key,parent))
        for ref in citations:
            sql('INSERT INTO qualification_reference VALUES(?,?,?,?,?)',
                (key,ref['ref'],None if ref['state']=='git' else ref['ref'],ref['text'],ref['state']))
        for path,n,line in anchors:
            sql('INSERT INTO acceptance_source VALUES(?,?,?,?,?)',(key,path,n,line,sources['sha256'][path]))
        for ch in children:
            cond=ch['id']
            sql('INSERT INTO acceptance_item VALUES(?,?,?,?,?,?)',
                (key,cond,ch['text'],ch['previous'],ch['result'],ch['basis']))
            if cond in reuse:
                sql('INSERT INTO evidence_reuse VALUES(?,?,?,?)',(key,cond,reuse[cond],cond))
            else:
                for pr in ch['probes']:
                    sql('INSERT INTO acceptance_probe VALUES(?,?,?,?,?,?,?)',(key,cond,*pr))
        rows.append(r)
    sql('DROP VIEW requirements')
    sql("CREATE VIEW requirements AS SELECT t.* FROM trace t JOIN acceptance_criterion a ON t.id=a.criterion_id")
    assert all(len(row)==len(header) for row in records) and len(rows)==len(records)
    save_csv('requirements.csv',header,records)
    labels={'full':'경로 확인','partial':'일부 구현','unknown':'미확인','absent':'미구현',
            'pass':'충족','blocked':'차단','gap':'미충족','failed':'실패'}
    save_csv('qualification-review.csv',
             ['ID','분야','세부 분야','요구사항','기준 출처','우선순위 제안','담당 제안','합격 기준','검증 방법',
              '구현 판정','검증 판정','검토 내용','판정 근거','상위 항목','원문 위치','출처 링크','설계 근거','시험·세부 조건','승인'],
             ([r['id'],r['domain'],r['family'],r['title'],ORIGIN[r['origin']],r['priority'],r['owner'],
               r['criterion'],r['method'],labels[r['impl']],labels[r['verdict']],r['observation'],r['why'],
               ' '.join(r['parents']),r['source'],' | '.join(c['url'] for c in r['citations']),
               ' | '.join(link(path,n) for path,n,_ in r['anchors']),
               ' | '.join(c['id']+' ('+c['result']+')' for c in r['children']),'']
              for r in rows if 'origin' in r))
    policy=reference()
    sql('INSERT INTO qualification_reference_model VALUES(?,?)',('shift_32_plus_1',json.dumps(policy)))
    for table in ('qualification','qualification_parent','qualification_reference','qualification_summary',
                  'qualification_run','evidence_reuse','requirement_register'):
        data=sql('SELECT * FROM '+table+' ORDER BY 1,2,3' if table!='qualification_parent' else 'SELECT * FROM qualification_parent ORDER BY 1,2')
        save_csv(table.replace('_','-')+'.csv',[col[0] for col in data.description],data)
    return dict(origin=ORIGIN,policy=policy,by_origin=dict(Counter(r['origin'] for r in rows if 'origin' in r)),
                tests={s:sum(len(m['tests']) for m in runs.values() if m['scope']==s) for s in ('rtl','model')})
