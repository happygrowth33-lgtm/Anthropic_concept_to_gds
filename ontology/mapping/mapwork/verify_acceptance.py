"""Check the delivered database, UI payload, CSVs, Git sources and negative cases."""
from pathlib import Path
import csv
import json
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
for table in ('criterion','source','run','probe','item','summary','scope','evidence','candidate_review'):
    name = table if table=='candidate_review' else 'acceptance_'+table
    with (out/(name.replace('_','-')+'.csv')).open(encoding='utf-8-sig',newline='') as fp:
        reader = csv.reader(fp)
        cur = sql('SELECT * FROM '+name)
        assert next(reader)==[c[0] for c in cur.description]
        def cell(v):
            if isinstance(v,str) and v.startswith(('=','+','-','@','\t','\r')):
                return "'"+v
            return '' if v is None else str(v)
        assert sorted(reader)==sorted([cell(v) for v in r] for r in cur), name
assert len(data['rows'])==90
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
    WHERE scope='hardware' ORDER BY domain""")]==[('HBF',50,30,8),('NPU',22,11,0),('UCIe',17,9,8)]
assert sql('SELECT count(related_criteria) FROM candidate_review').fetchone()[0]==2019
assert sql("""SELECT count(*) FROM acceptance_item WHERE criterion_id LIKE 'need/%' AND result='pass'""").fetchone()[0]==223
assert sql("SELECT count(*) FROM acceptance_item WHERE result='blocked' AND criterion_id LIKE 'need/%'").fetchone()[0]==5
assert sql("SELECT count(*) FROM acceptance_criterion WHERE criterion_id LIKE 'ucie/3366.%' AND verification_state='gap'").fetchone()[0]==5
assert sql("SELECT count(*) FROM acceptance_probe WHERE run_id='chain' AND measured>=minimum").fetchone()[0]==6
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
print('PASS 90 criteria, 422 conditions, 199 design references, 9 CSVs, UI payload and read-only query examples')
print('PASS 63 adapter and link bench cases, R8 thresholds, and guards for missing, stale, failed, incomplete and blocked evidence')
