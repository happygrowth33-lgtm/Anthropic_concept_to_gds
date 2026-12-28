"""Check the delivered database, UI payload, CSVs, Git sources and negative cases."""
from pathlib import Path
import csv
import json
import re
from ac.qualification.install import test_level
from ac.qualification.replay import EXPECTED
from ac.qualification.shift import reference
import sqlite3
import sys
from ac.capture import HERE, capture
from ac.evaluate import get_chain, get_link, all_required, decide, digest, load

out = Path(sys.argv[1] if len(sys.argv)>1 else '.').resolve()
con = sqlite3.connect(f'file:{out}/trace.sqlite?mode=ro',uri=True)
con.row_factory = sqlite3.Row
sql = con.execute
page = (out/'index.html').read_text()
data = json.loads(page.split('id="data">')[1].split('</script>')[0])['acceptance']
assert data['summary'] == [dict(r) for r in sql('SELECT * FROM acceptance_summary ORDER BY domain')]
assert data['scopes'] == [dict(r) for r in sql('SELECT * FROM acceptance_scope ORDER BY domain,scope')]
assert not sql('PRAGMA foreign_key_check').fetchall()
assert sql('PRAGMA integrity_check').fetchone()[0]=='ok'
assert not sql("SELECT 1 FROM trace WHERE acceptance IS NOT NULL").fetchone()
for table in ('criterion','source','run','probe','item','summary','scope','evidence','candidate_review',
              'qualification','qualification_parent','qualification_reference','qualification_summary',
              'qualification_run','evidence_reuse','requirement_register'):
    name = table if table.startswith('qualification') or table in ('candidate_review','evidence_reuse','requirement_register') else 'acceptance_'+table
    with (out/(name.replace('_','-')+'.csv')).open(encoding='utf-8-sig',newline='') as fp:
        reader = csv.reader(fp)
        cur = sql('SELECT * FROM '+name)
        assert next(reader)==[c[0] for c in cur.description]
        def cell(v):
            if isinstance(v,str) and v.startswith(('=','+','-','@','\t','\r')):
                return "'"+v
            return '' if v is None else str(v)
        assert sorted(reader)==sorted([cell(v) for v in r] for r in cur), name
assert len(data['rows'])==200
assert data['related']=={k:r.split() for k,r in sql('SELECT item_id,related_criteria FROM candidate_review') if r}
assert capture()==load(HERE/'sources.json')
assert not sql("""SELECT 1 FROM acceptance_item i WHERE result='pass' AND NOT EXISTS
  (SELECT 1 FROM acceptance_evidence e WHERE e.criterion_id=i.criterion_id AND
  e.condition_id=i.condition_id AND outcome='pass')""").fetchone()
for row in data['rows']:
    k=row['id']
    r=sql('SELECT * FROM acceptance_criterion WHERE criterion_id=?',(k,)).fetchone()
    assert (r['criterion'],r['implementation_state'],r['verification_state'],r['decision_reason'])==(
        row['criterion'],row['impl'],row['verdict'],row['why'])
    assert not r['approval']
    assert [list(x) for x in sql('SELECT path,line_number,excerpt FROM acceptance_source WHERE criterion_id=? ORDER BY rowid',(k,))]==row['anchors']
    assert [list(x) for x in sql('SELECT condition_id,result FROM acceptance_item WHERE criterion_id=? ORDER BY rowid',(k,))]==[[x['id'],x['result']] for x in row['children']]
    if row['verdict']=='pass':
        assert row['impl'] in ('model','full') and row['children'] and all(x['result']=='pass' for x in row['children'])
    assert row['verdict']==decide(row['impl'],[x['result'] for x in row['children']])
for run in data['runs'].values():
    assert digest(HERE.parent.parent/run['path'])==run['sha256']
assert [tuple(x) for x in sql("""SELECT domain,total,implemented,verified FROM acceptance_scope
    WHERE scope='hardware' ORDER BY domain""")]==[
        ('HBF',50,30,8),('NAND',44,25,25),('NPU',22,11,0),('SYS',38,5,5),('TSV',28,3,3),('UCIe',17,9,8)]
assert sql('SELECT count(related_criteria) FROM candidate_review').fetchone()[0]==2031
assert sql("""SELECT count(*) FROM acceptance_item WHERE criterion_id LIKE 'need/%' AND result='pass'""").fetchone()[0]==225
assert sql("SELECT count(*) FROM acceptance_item WHERE result='blocked' AND criterion_id LIKE 'need/%'").fetchone()[0]==5
assert sql("SELECT count(*) FROM acceptance_criterion WHERE criterion_id LIKE 'ucie/3366.%' AND verification_state='gap'").fetchone()[0]==5
assert sql("SELECT count(*) FROM acceptance_probe WHERE run_id='chain' AND measured>=minimum").fetchone()[0]==6
with (out/'requirements.csv').open(encoding='utf-8-sig',newline='') as fp:
    assert sorted(r['ID'] for r in csv.DictReader(fp)) == sorted(r[0] for r in sql('SELECT id FROM requirements'))
with (out/'qualification-review.csv').open(encoding='utf-8-sig',newline='') as fp:
    review=list(csv.DictReader(fp))
assert len(review)==110
for r in review:
    db=sql("SELECT * FROM requirement_register WHERE criterion_id=?",(r['ID'],)).fetchone()
    assert (r['합격 기준'],r['검증 방법'],r['우선순위 제안'])==(db['criterion'],db['verification_method'],db['priority'])
    assert (r['검증 판정']=='충족')==(db['verification_state']=='pass')
    assert (r['구현 판정']=='경로 확인')==(db['implementation_state']=='full')
    assert not r['승인']
assert dict(sql('SELECT origin,count(*) FROM qualification GROUP BY origin'))=={'spec':28,'design':52,'proposal':30}
assert sql("SELECT count(*) FROM acceptance_item").fetchone()[0]==578
assert sql("SELECT count(*) FROM acceptance_source").fetchone()[0]==336
assert sql("SELECT verification_state FROM acceptance_criterion WHERE criterion_id='nand/N30'").fetchone()[0]=='blocked'
assert not sql("""SELECT 1 FROM acceptance_criterion JOIN acceptance_evidence USING(criterion_id)
        JOIN qualification_run USING(run_id) WHERE verification_state='pass' AND scope='model'""").fetchone()
assert [r[0] for r in sql("""SELECT criterion_id FROM acceptance_criterion
    WHERE domain='TSV' AND verification_state='pass' ORDER BY 1""")]==['tsv/T01','tsv/T02','tsv/T03']
storage=load(HERE/'runs/storage.json')['runs']
logs=(HERE/'runs/storage-summary.log').read_text()
parts=re.split(r'^\[(\w+)\]\n',logs,flags=re.M)
sections=dict(zip(parts[1::2],parts[2::2]))
assert 'NOT NOTICED' in sections.pop('wrong') and set(sections)==set(storage)==set(EXPECTED)
for name,run in storage.items():
    text=sections[name]
    if name in ('wrong69','misuse'):
        assert 'NOT NOTICED' not in text
        pairs=re.findall(r'^misuse (\d+): (.+)$',text,re.M)
        assert dict(pairs)==run['notes']
        cases={'misuse_'+n:'pass' for n,_ in pairs}
    else:
        cases={test:result.lower() for test,result in re.findall(r'\*\* \w+\.(\w+)\s+(PASS|FAIL)\s+',text)}
        assert 'FAIL=0' in text
    assert len(cases)==EXPECTED[name] and cases==run['tests'] and set(cases.values())=={'pass'},name
assert test_level([('nand','timing','pass',None,None)],storage,all_required)[0]=='gap'
assert test_level([('vertical','reset','failed',None,None)],storage,all_required)[0]=='failed'
policy=reference()
assert (policy['single_positions'],policy['double_pairs'])==(64,885) and policy==data['extra']['policy']
log = {}
for line in (HERE/'runs/rtl-summary.log').read_text().splitlines():
    if line.startswith('['):
        current = log[line.strip('[]')] = {}
    if line.startswith('**'):
        _, test, status, *_ = line.split()
        current[test.split('.',1)[1]] = status
for run,n in [('func',45),('link',16),('stream',1),('format6',1)]:
    rec=load(HERE/'runs'/(run+'.json'))
    tests=get_link(run,rec)[1]
    assert len(tests)==n and tests=={k:v.lower() for k,v in log[run].items()}
    assert set(tests.values())=={'pass'}
    next(iter(rec.values()))['bench']='changed'
    assert set(get_link(run,rec)[1].values())=={'stale'}
assert 'excluded-incomplete-hbf-top' not in data['runs']
assert all_required([])=='gap'
assert decide('full',[])=='gap'
assert decide('partial',['pass'])=='gap'
assert decide('deferred',['pass'])=='deferred'
assert decide('full',['pass','blocked'])=='blocked'
assert decide('full',['pass','older'])=='gap'
chain=load(HERE/'runs/chain.json')
def outcome():
    return all_required([x for _,x in get_chain(chain)])
assert outcome()=='pass'
chain['rows'][-1]['use']=0.68999
assert outcome()=='failed'
chain['rows'][-1]['use']=0.69
assert outcome()=='pass'
chain['rows'].pop()
assert outcome()=='missing'
con.executescript((HERE.parent.parent/'queries.sql').read_text())
print('PASS 200 criteria, 578 conditions, 336 design references, 16 SQL exports, 2 review CSVs, UI payload and read-only query examples')
print('PASS 46 RTL and 33 model cases checked against logs, model-only guard, separate 64 single / 885 double TSV policy cases')
print('PASS 63 adapter and link bench cases, R8 thresholds, and guards for missing, stale, failed, incomplete and blocked evidence')
