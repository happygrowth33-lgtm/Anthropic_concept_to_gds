"""Rebuild the firmware, SDD, acceptance and mapping overlays from the two V1 snapshots and the immutable crosswalk. Requires only Python 3.10+."""
from pathlib import Path
import sys,sqlite3,collections,hashlib,csv,json,shutil,re
here=Path(__file__).resolve().parent
src=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else here.parent/'generated'
dest=Path(sys.argv[2]).resolve() if len(sys.argv)>2 else here.parent/'mapped'
assert src!=dest and not dest.is_relative_to(src)
dest.mkdir(parents=True,exist_ok=True)
def sha(b):return hashlib.sha256(b).hexdigest()
def save_csv(name,header,rows):
 with (dest/name).open('w',encoding='utf-8-sig',newline='') as fp:
  def safe(x):return "'"+x if isinstance(x,str) and x.startswith(('=','+','-','@','\t','\r')) else x
  w=csv.writer(fp);w.writerow(header)
  for a in rows:w.writerow([safe(x) for x in a])
for x in ['trace.sqlite','index.html']:
 assert sha((src/x).read_bytes()) in (here/'inputs.sha256').read_text()
shutil.copyfile(src/'trace.sqlite',dest/'trace.sqlite')
# The reviewed design DB is byte-stable. Ship the linked physical inventory next to it.
if dest!=here.parent:
 for name in ('physical.sqlite','physical.html'):
  shutil.copyfile(here.parent/name,dest/name)
for f in ['clause-trace.csv','requirements.csv','figures-and-tables.csv','review-actions.csv']:shutil.copyfile(src/f,dest/f)
con=sqlite3.connect(dest/'trace.sqlite');con.row_factory=sqlite3.Row;sql=con.execute
con.executescript((here/'schema.sql').read_text())
raw=(src/'index.html').read_text()
p=json.loads(raw.split('id="data">')[1].split('</script>')[0])
assert p['sha']=='c7a349799b765724603b5a0f43693a98dc12babf'
c=p['cards'];q=p['inv'];rmap={v['id']:v for v in q['rows'] if v['flag']=='candidate'}
org={'added':'신규 연결','revised':'주 대상 수정','enriched':'보조 연결 추가','split':'NPU 원문 분해','prior':'기존 제안 유지'}
scope={'functional':'기능·동작','interface':'인터페이스','physical':'물리·신뢰성','verify':'검증 절차','basis':'산정·가정','process':'업무 지침','context':'참고·문맥','derived':'분해 조건','inherited':'기존 분류 검토 전'}
p['labels']=dict(origin=org,scope=scope)
cats={'contract':'동작과 인터페이스','physical':'전기·물성','compute':'계산 다이','ucie':'UCIe 구현','ops':'개발 운영','arch':'아키텍처 가정','dv':'검증 계획','layout':'물리 설계'}
topics={}
for t in (here/'topics.txt').read_text().splitlines():
 if t.startswith('#') or not t:continue
 tid,name,im,te,reports=t.split('|');group=tid.split('/')[0]
 assert tid not in c
 msg={'physical':'소자·패키지 특성 또는 공급사 측정 자료가 필요합니다. 해당 물리 시험 성적서는 연결되지 않았습니다.',
      'ops':'개발 운영 및 참조 기록입니다. 제품 기능 달성률 계산에서 제외합니다.',
      'arch':'설계 대안 또는 산정 조건입니다. 채택된 구성과 비교한 후 적용 범위를 정해야 합니다.',
      'ucie':'내부 설계 기준입니다. UCIe 3.0 및 AoU 0.8 전문과의 독립 대조가 필요합니다.',
      'layout':'물리 설계 자료의 위치입니다. 해당 리비전의 코너별 보고서와 판정 기준이 필요합니다.',
      'dv':'관련 점검 방법을 찾기 위한 분류입니다. 실제 실행 범위와 판정은 개별 결과에서 확인해야 합니다.'}.get(group,'설계 및 검증 자료를 찾기 위한 주제입니다. 각 원문 조건의 충족 여부는 따로 검토해야 합니다.')
 if tid=='compute/group':msg='축소 형상의 태그 검사는 통과했습니다. 전체 형상은 두 모델의 엔진 설정이 없어 테이블 생성 단계에서 중단됐습니다. RTL의 응답 순서와 스텝 경계 검증은 별도입니다.'
 a={'id':tid,'kind':'TOPIC','name':name,'ref':cats[group],'src':'','text':msg,'state':'topic','previous':'','how':'','gap':msg,'impl':im.split(),'test':te.split(),'results':reports.split(),'doc':[],'links':[]}
 c[tid]=topics[tid]=a
 sql('insert into trace(id,domain,title,spec_ref,source,requirement,evidence_state,implementation,gap,provenance)values(?,?,?,?,?,?,?,?,?,?)',(tid,'TOPIC',name,a['ref'],'mapwork/topics.txt',None,'topic',im,msg,'V2 review topic'))
 sql('insert into target_topic values(?,?,?)',(tid,group,msg))
 for role in ('impl','test','results'):
  for loc in a[role]:
   f=loc.split('::')[0]
   sql('insert into artifact values(?,?,?,?,1)',(tid,role,f,loc))
   if f not in p['files']:p['files'][f]={'exists':True}
for k,v in [('overlay','V2'),('baseline_db_sha256',sha((src/'trace.sqlite').read_bytes())),('mapping_digest',sha((here/'crosswalk.jsonl').read_bytes()))]:sql('insert into metadata values(?,?)',(k,v))
rank={};prior={x['id']:dict(x)for x in sql('select * from review_queue')}
for j,s in enumerate((here/'crosswalk.jsonl').read_text().splitlines()):
 d=json.loads(s);i=d['id'];r=rmap[i];v=prior[i];rank[i]=j
 assert v['proposed_parent']==d['previous']==(r['parent'] or None)
 assert sha(v['text'].encode())==d['source_sha']==sha(r['text'].encode())
 first,*others=d['targets'];origin=d['origin'];k=d['scope'];method=d['method'];owner=d['owner']
 assert first in c and method.strip(),i
 a=c[first]; near=d.get('near',[])
 r.update(parent=first,related=others,origin=origin,scope=k,owner=owner,method=method,near=near,before=d['previous']or'',mapping=origin,span=d.get('span',[]))
 sql('update source_item set proposed_parent=?,mapping=?,proposed_method=? where id=?',(first,origin,method,i))
 sql('insert into mapping values(?,?,?,?,?,?,?,?,?,?,?)',(i,d['previous'],first,origin,k,owner,method,d['source_sha'],*d.get('span',[None,None]),'pending'))
 for n,t in enumerate(d['targets']):
  sql('insert into mapping_link values(?,?,?)',(i,t,'related' if n else 'primary'))
  if t in topics and n and first not in c[t]['links']:c[t]['links'].append(first)
 for h in near:
  basis='HBF §6 profile list' if h=='clause/ucie_3366' else 'same-page text span and target'
  sql('insert into source_anchor values(?,?,?)',(i,h,basis))
assert len(rank)==len(rmap)
p['tagRuns']=[]
for model,label in [('mini','demo_a · demo_b'),('m4','MiniMax M4'),('ds','DeepSeek-V4.1-Flash')]:
 f='group-'+model+'.log';txt=(here/f).read_text();small=model=='mini'
 if small:assert txt.count('good  ')==8 and txt.count(': found,')==16 and txt.endswith('PASS\n')
 else:assert "KeyError: 'engine'" in txt
 command='python tb/soc/ref/test_tags.py small' if small else 'WAVES=2 CONTEXT=94144 LAYERS=0 python tb/soc/ref/test_tags.py '+('minimax-m4' if model=='m4' else 'deepseek-v4.1-flash')
 status='pass' if small else 'blocked'
 info='두 모델 × 웨이브 1·2 × 레이어 2·3에서 8개 정상 구성과 16개 누락 주입 검사 통과' if small else '엔진 설정이 누락되어 mktable.py 339행에서 실행 테이블 생성 중단'
 sql('insert into mapping_check values(?,?,?,?,?,?,?,?)',('tags-'+model,'compute/group',command,label,status,info,'mapwork/'+f,sha(txt.encode())))
 p['tagRuns'].append(dict(name=label,command=command,outcome=status,note=info,log=txt))
for line in (here/'focus.txt').read_text().splitlines():
 if not line or line.startswith('#'):continue
 i,label,info,impl,check,method=line.split('|')
 r=rmap[i];r['focus']=dict(label=label,info=info,impl=impl.split(),check=check.split(),method=method)
 sql('insert into item_observation values(?,?,?,?)',(i,label,info,method))
 for kind,refs in [('implementation',impl),('related check',check)]:
  for ref in refs.split():
   f,no=ref.rsplit(':',1)
   sql('insert into item_reference values(?,?,?,?)',(i,kind,f,int(no)))
p['fileSummary']=[dict(r)for r in sql('select * from candidate_file_summary')]
for row in sql("select * from candidate_files"):
 rmap[row['item_id']]['links3']=''.join(str(x) for x in row[1:])
print(p['fileSummary'])
con.commit()
def url(x):
 return x['source']+'#page='+str(x['page']) if x['page'] else p['repo']+'/blob/'+p['sha']+'/'+x['source']+'#'+x['locator'].split('.')[0]
def combine(a):return ' | '.join(dict.fromkeys(a))
def source_rows(view):
 for x in sql('select * from '+view):yield [*x,url(x)]
head='ID,분류,출처,원문위치,PDF쪽,절,문맥,후보내용,종류,처리,중복원본ID,상위항목후보,연결구분,검증방법제안,유의사항,원문링크'.split(',')
save_csv('source-ledger.csv',head,source_rows('source_item'))
save_csv('candidates.csv',head,source_rows('review_queue'))
meta='후보 ID,분야,변경 유형,분류,원문,주 대상 ID,주 대상 이름,주 대상 구분,연관 대상,담당 제안,검토 및 검증 방법,위치가 겹치는 문장,기존 주 대상,검토 상태,상위 상태만,주 대상 구현·분석 파일,주 대상 시험 위치,주 대상 결과 파일,근거 범위,원문 출처,위치,원문 링크,참고,연결 파일 유형 RTL·점검·결과,세부 확인 유형,확인 내용,코드 위치,관련 점검 위치,추가 점검'.split(',')
attached=collections.defaultdict(lambda:collections.defaultdict(list))
for a in sql('select * from artifact where available=1 order by trace_id,locator'):
 attached[a['trace_id']][a['role']].append(a['locator'])
def mapping_rows(which):
 for r in sorted(rmap.values(),key=lambda x:(list(org).index(x['origin']),rank[x['id']])):
  if which and r['origin']!=which:continue
  k=r['parent'];a=c[k];b=attached[k];y=r['scope']
  note='주 대상과 관련된 파일이다. 개별 후보 통과 및 승인 상태는 미판정이다.'
  if y in ('context','process'):note='제품 기능 집계 제외'
  elif k in topics:note=a['gap']
  if r['mode']=='unconfirmed' or r['domain']=='UCIe':note+=' UCIe 전체 규격과의 대조는 미완료다.'
  yield [r['id'],r['domain'],org[r['origin']],scope[y],r['text'],k,a['name'],a['kind'],combine(r['related']),r['owner'],r['method'],combine(r['near']),r['before'],'미검토',a['state'],*[combine(b[j])for j in ['impl','test','results']],note,r['source'],r['locator'],url(r),r['note'],r['links3'].replace('1','Y').replace('0','·'),*([r['focus']['label'],r['focus']['info'],combine(r['focus']['impl']),combine(r['focus']['check']),r['focus']['method']] if 'focus'in r else ['']*5)]
save_csv('mapping.csv',meta,mapping_rows(''))
save_csv('new-374.csv',meta,mapping_rows('added'))
save_csv('revised.csv',meta,mapping_rows('revised'))
for view,filename in [('candidate_file_summary','file-coverage.csv'),('item_observation','observations.csv'),('item_reference','exact-lines.csv'),('mapping_link','links.csv'),('source_anchor','anchors.csv'),('target_topic','topics.csv'),('mapping_summary','counts.csv'),('mapping_check','tag-checks.csv'),('topic_evidence','topic-evidence.csv'),('artifact','artifacts.csv')]:
 z=sql('select * from '+view);save_csv(filename,[a[0]for a in z.description],z)
for file in ['links.csv','artifacts.csv']:assert (dest/file).stat().st_size>0
res=[]
def test(key,expr,n):
 actual=sql(expr).fetchone()[0];assert actual==n,(key,n,actual);res.append(f'PASS {key} {actual}')
for key,n in [('review_queue',2137),('mapping',2137),('mapped_candidates',2137),('requirements',73),('hbf_clause',326),('source_item',3815),('object',1500),('edge',3652),('mapping_link',3345),('evidence',640),('mapping_check',3),('item_observation',14),('candidate_files',2137),("mapping where origin='added'",374),("mapping where origin='revised'",260),("mapping where origin='enriched'",431),("mapping where origin='prior'",993),("mapping where origin='split'",79),("review_queue where proposed_parent is null",0),("source_item where disposition='change'",374),("trace where acceptance is not null",0),("mapping_link where relation='primary'",2137),("mapping m join review_queue r on r.id=m.item_id where r.proposed_parent!=m.primary_id",0),("mapping m where not exists (select 1 from mapping_link l where l.item_id=m.item_id and l.target_id=m.primary_id and relation='primary')",0),("source_anchor where clause_id='clause/ucie_3366'",5),("target_topic t where not exists(select 1 from mapping_link l where l.target_id=t.id)",0),('pragma_foreign_key_check',0)]:
 test('baseline requirements' if key=='requirements' else key,'select count(*) from '+key,n)
test('integrity','pragma integrity_check','ok')
print('topics',len(topics),'anchors',sql('select count(*),count(distinct item_id),count(distinct clause_id) from source_anchor').fetchone()[:])
print('targets',list(map(tuple,sql("select parent_domain,count(*) from mapped_candidates where origin='added' group by 1"))))
print('all primary',list(map(tuple,sql("select parent_domain,count(*) from mapped_candidates group by 1"))))
print('topics',list(map(tuple,sql("select category,count(*),count(distinct t.id) from mapped_candidates m join target_topic t on t.id=m.primary_id where m.origin='added' group by 1"))))
print('links',list(map(tuple,sql("select domain,count(*),sum(origin='added'),sum(origin='revised'),sum(origin='enriched'),sum(origin='prior') from mapped_candidates group by 1"))))
print('non-product',sql("select count(*) from mapping where scope in ('context','process')").fetchone()[0])
print('logged checks',sql('select count(*) from topic_evidence').fetchone()[0])
from ac.evaluate import install
install(con,p,src,save_csv)
from sdd.build import install as install_sdd
install_sdd(con,p,save_csv)
from kb.build import install as install_kb
(dest/'fw-interface.json').write_text(install_kb(con,p,save_csv))
for expr,n in [('sdd_ard',7),('sdd_soc',22),('sdd_subsystem',49),('sdd_ip',200),
               ("sdd_path WHERE role='primary'",200),('sdd_step',44),('acceptance_criterion',200),('requirements',200),('qualification',110),('acceptance_item',578),('acceptance_source',336),
               ('candidate_review',2137),('acceptance_criterion WHERE approval IS NOT NULL',0),
               ("acceptance_probe WHERE run_id='chain'",6),('pragma_foreign_key_check',0)]:
 test(expr,'SELECT count(*) FROM '+expr,n)
test('acceptance integrity','pragma integrity_check','ok')
(dest/'CHECKS.txt').write_text('\n'.join(res)+'\n')
con.close()
if (here/'render.py').exists():
 from render import render
 (dest/'index.html').write_text(render(here,raw,p))
else:(dest/'index.html').write_text('<script type="application/json" id="data">'+json.dumps(p,ensure_ascii=False).replace('<','\\u003c')+'</script>')
