import csv,sqlite3,subprocess,hashlib,json,sys
from pathlib import Path
src=Path(sys.argv[1] if len(sys.argv)>1 else 'mapped')
git=Path(sys.argv[2] if len(sys.argv)>2 else '/workspace/Anthropic_concept_to_gds')
co=sqlite3.connect(src/'trace.sqlite')
co.row_factory=sqlite3.Row
sha=co.execute("select value from metadata where key='sha'").fetchone()[0]
cmd=lambda *xs:subprocess.check_output(['git','-C',str(git),*xs])
paths=set(cmd('ls-tree','-r','--name-only',sha).decode().splitlines())
missing=[r['path']for r in co.execute('select distinct path from artifact where available=1') if r['path'] not in paths]
print('Missing baseline files',len(missing),missing[:10])
assert not missing
cache={}
def read(p):
 assert p in paths
 if p not in cache:cache[p]=cmd('show',sha+':'+p).decode().splitlines()
 return cache[p]
for row in co.execute('select * from item_reference'):
 assert 0<row['line_number']<=len(read(row['path'])),row['path']
for row in co.execute("select distinct source,locator from review_queue where page is null"):
 line=int(row['locator'].split('.')[0][1:]);assert line<=len(read(row['source'])),row['source']
for r in co.execute('select * from artifact join target_topic on trace_id=id'):
 if '::' in r['locator']:assert 'def '+r['locator'].split('::')[1]+'(' in '\n'.join(read(r['path']))
def load(name):
 return list(csv.DictReader((src/name).open(encoding='utf-8-sig',newline='')))
m=load('mapping.csv');q=load('new-374.csv');h=(src/'index.html').read_text().split('id="data">')[1].split('</script>')[0]
a=json.loads(h);u={t['id']:t for t in a['inv']['rows']if t['flag']=='candidate'}
b={r['item_id']:r for r in co.execute('select * from mapping')}
assert len(m)==len(b)==len(u)==2137
for r in m:
 i=r['후보 ID'];t=u[i];d=b[i]
 assert r['주 대상 ID']==t['parent']==d['primary_id']
 assert t['before']==r['기존 주 대상']==(d['previous_parent']or'')
 assert r['검토 및 검증 방법']==t['method']==d['proposed_check']
 assert t['related']==([x.strip()for x in r['연관 대상'].split('|')]if r['연관 대상']else[])
 assert t['origin']==d['origin']
 assert t['links3'].replace('1','Y').replace('0','·')==r['연결 파일 유형 RTL·점검·결과']
assert len(q)==374 and q==m[:374] and not any(r['기존 주 대상']for r in q)
assert sum(r['세부 확인 유형']!='' for r in m)==14
assert a['fileSummary']==[dict(r) for r in co.execute('select * from candidate_file_summary')]
assert sum(r['all_three']for r in a['fileSummary'])==1600
for i in ('group-mini.log','group-m4.log','group-ds.log'):
 loc=Path(__file__).parent/i
 assert hashlib.sha256(loc.read_bytes()).hexdigest()==co.execute("select log_sha256 from mapping_check where log_path=?",('mapwork/'+i,)).fetchone()[0]
print('PASS all declared available artifact paths, source line bounds, new test names, observation line bounds, 3 run log digests, and 2137 HTML/CSV/DB pairs')
