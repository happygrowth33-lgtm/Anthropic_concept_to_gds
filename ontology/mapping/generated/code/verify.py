"""Offline structural and evidence checks for the delivered c7a3497 snapshot."""
from pathlib import Path
from collections import Counter
import csv,json,sqlite3,sys,xml.etree.ElementTree as ET
here=Path(__file__).resolve().parent
root=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else here.parent
db=sqlite3.connect((root/'trace.sqlite').as_uri()+'?mode=ro',uri=True)
def scalar(q):
    return db.execute(q).fetchone()[0]
def counts(q):return dict(db.execute(q))
def num(q,expect):
    got=scalar('SELECT count(*) FROM '+q)
    assert got==expect,(q,got,expect)
    print('PASS',q,expect)
assert scalar('PRAGMA integrity_check')=='ok'
assert db.execute('PRAGMA foreign_key_check').fetchall()==[]
num('object',1500);num('edge',3652);num('evidence',640);num('requirements',73)
num('hbf_clause',326);num('hbf_test',1723);num('review_queue',2137);num('source_item',3815)
num("source_item where disposition='change'",374);num("review_queue where proposed_parent is null",374)
num("review_queue where page is not null",1139);num('spec_locator',326)
num("pdf_index where kind='Table'",36);num("pdf_index where kind='Figure'",53)
num('pdf_page',130);num('paper',25);num("review_queue WHERE mode='decomposed'",79)
num("review_queue WHERE mode='explicit' AND page=78",9)
num("scenario where trace_id='pkg/integrated' AND passed=1",4)
num("artifact where role='impl' and available=0",0)
num("trace where acceptance is not null",0)
num("local_change where object_id like 'clause/%'",42)
num("local_change where object_id like 'need/%'",4)
num("hbf_issue",5);num("changed where type='need'",12)
assert counts('SELECT domain,count(*) FROM review_queue GROUP BY domain')=={'HBF':1223,'NPU':506,'UCIe':335,'SoC':73}
assert counts("select current_state,count(*) from hbf_clause group by current_state")=={'tested':173,'failed':5,'older':109,'no result':9,'no test':12,'weak':18}
num("hbf_clause h left join local_change d on h.clause_id=d.object_id where coalesce(d.after,h.current_state)='tested'",215)
num("review_queue r LEFT JOIN source_item s ON r.id=s.id WHERE s.id IS NULL",0)
num("source_item r LEFT JOIN source_item s ON r.duplicate_of=s.id WHERE r.disposition='duplicate' AND s.id IS NULL",0)
assert scalar("select count(distinct trace_id) from artifact where role='impl' and path='rtl/ucie/ucie_adapter.sv'")>1
x=ET.parse(here/'checks/write.xml').findall('.//testcase');assert len(x)==46
assert not any(el.find(q) is not None for el in x for q in ['failure','error','skipped'])
html=(root/'index.html').read_text()
p=json.loads(html.split('id="data">')[1].split('</script>')[0])
assert len(p['inv']['rows'])==3815 and p['sha']==scalar("SELECT value FROM metadata WHERE key='sha'")
assert p['control']['previous_benches']['diffs']=={'need':0,'clause':0,'test':0}
assert len(p['rerun']['delta'])==88
assert len(p['checks']['order'].splitlines())==8 and 'all the same' in p['checks']['ref'] and 'Ran 8 tests' in p['checks']['io']
for f,n in [('source-ledger',3815),('candidates',2137),('requirements',73),('clause-trace',1723),('figures-and-tables',89)]:
 with open(root/(f+'.csv'),encoding='utf-8-sig',newline='')as h:rows=list(csv.reader(h))
 assert len(rows)==n+1 and all(len(v)==len(rows[0])for v in rows)
 if f=='candidates':assert {r[0]for r in rows[1:]}=={r['id']for r in p['inv']['rows'] if r['flag']=='candidate'}
print('PASS HTML, SQLite, CSV, review links, XML and local checks')
