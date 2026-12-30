from pathlib import Path
import csv,json,sqlite3,collections,hashlib
from enrich import enhance
HERE=Path(__file__).resolve().parent
def savecsv(file,cols,rows):
    def safe(value):
        if isinstance(value,str) and value.lstrip().startswith(('=','+','-','@')):return "'"+value
        return value
    with file.open('w',encoding='utf-8-sig',newline='')as f:
        w=csv.writer(f);w.writerow(cols)
        for row in rows:w.writerow([safe(x) for x in row])
def finish(p,inv,folder):
    p['inv']=enhance(inv,p)
    cr=json.loads((HERE/'checks/rerun.json').read_text())
    assert cr['sha']==p['sha']
    p['rerun']=cr
    rows=inv['rows'];db=sqlite3.connect(folder/'trace.sqlite')
    db.execute('PRAGMA foreign_keys=ON')
    db.executemany('insert into pdf_page values(?,?,?,?,?,?)',inv['pages'])
    db.executemany('insert into pdf_index values(?,?,?,?)',inv['index'])
    db.executemany('insert into paper values(?,?,?,?)',inv['papers'])
    db.executemany('insert into spec_locator values(?,?,?)',[(k,v,p['objects'][k]['line'])for k,v in inv['linepg'].items()])
    db.executemany('insert into local_change values(?,?,?,?,?)',[(k,*v,cr['command'],cr['after']['sources'])for k,v in cr['delta'].items()])
    db.executemany('insert into metadata values(?,?)',[('spec_url',inv['hbf']),('spec_sha256',inv['hash']),('rerun',json.dumps(cr))])
    actions=[('A01','need/collect',cr['command'],'HBF DV','local pass · review pending','Review the 46 XML cases and 42 clause deltas before publishing'),
    ('A02','finding/own.1','test_link_start in stack and npu','Link DV','review pending','Two current source digests and all specified startup conditions'),
    ('A03','finding/own.2','level_kept, two_wait, false_losses','HBF read + DV','unlinked tests','Preserve read level semantics while moving a page'),
    ('A04','clause/ucie_3366','Obtain applicable AoU profile and independent decoder','Link architecture','source required','Five separate feature results and interop review'),
    ('A05','npu/R3','Check binary identity and allowed parameter matrix','Compute DV','limited evidence','Complete R4, R5, R6 matrix'),
    ('A06','npu/R1','Compare workload and number of experts with the brief','NPU architect','baseline discrepancy','Match both control and experiment configurations')]
    db.executemany('insert into action_review values(?,?,?,?,?,?)',actions)
    p['actions']=actions
    fields='id domain source locator page section context text mode flag duplicate_of parent mapping method note'.split()
    def torow(r):
        return [r[f] or None for f in fields]
    db.executemany('insert into source_item values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',map(torow,rows))
    db.commit()
    assert db.execute('pragma integrity_check').fetchone()[0]=='ok'
    assert not db.execute('pragma foreign_key_check').fetchall()
    assert not db.execute('select * from trace where acceptance IS NOT NULL').fetchall()
    for k,(before,after) in cr['delta'].items():assert p['objects'][k]['state']==before
    cols='ID 분류 출처 원문위치 PDF쪽 절 문맥 후보내용 종류 처리 중복원본ID 상위항목후보 연결구분 검증방법제안 유의사항'.split()
    def link(r):
        if r['page']:return r['source']+'#page='+str(r['page'])
        return p['repo']+'/blob/'+p['sha']+'/'+r['source']+'#'+r['locator'].split('.')[0]
    for nm,subset in [('candidates',[r for r in rows if r['flag']=='candidate']),('source-ledger',rows)]:
        savecsv(folder/(nm+'.csv'),cols+['원문링크'],(torow(r)+[link(r)]for r in subset))
    savecsv(folder/'clause-trace.csv','기능ID 문장ID 원문쪽 원문행 문장내용 저장판정 현재판정 로컬재시험후판정 시험ID 시험상태 결과파일 실행명령 입력서명 결과 입력일치'.split(),db.execute('''SELECT t.requirement_id,t.clause_id,l.page,c.spec_line,c.statement,c.saved_state,c.current_state,coalesce(x.after,c.current_state),t.test_id,t.test_state,t.file,t.command,t.digest,t.result,t.matches_inputs
      FROM hbf_test t JOIN hbf_clause c USING(requirement_id,clause_id) JOIN spec_locator l USING(clause_id) LEFT JOIN local_change x ON x.object_id=t.clause_id'''))
    savecsv(folder/'review-actions.csv','ID 근거ID 조치 검토역할 상태 종료기준'.split(),actions)
    savecsv(folder/'figures-and-tables.csv',['종류','번호','제목','페이지','원문'],[x+[inv['hbf']+'#page='+str(x[-1])]for x in inv['index']])
    db.close()
    print('Review categories',inv['stats'])
    print('Proposed mapping',collections.Counter(r['mapping'] for r in rows if r['flag']=='candidate'))
    print('OCP rows',sum(1 for r in rows if r['page'] and r['flag']=='candidate'))
    print('Sources',len(inv['papers']))
