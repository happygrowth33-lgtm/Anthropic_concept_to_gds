"""Check the four-level assignments and ensure shared checks do not inflate progress."""
import csv
import json
from pathlib import Path
import sqlite3
import sys

from sdd.build import EXPORTS, STATE
from sdd import planning, physical
from sdd.capture import HERE, snapshot

out=Path(sys.argv[1] if len(sys.argv)>1 else '.').resolve()
db=sqlite3.connect(f'file:{out}/trace.sqlite?mode=ro',uri=True)
db.row_factory=sqlite3.Row
sql=db.execute
physical.check_files(out)
assert 'href="physical.html#req/' in (out/"index.html").read_text()
print('PASS package inventory, 53 baseline layouts and 139 physical RTL links')
catalog=planning.validate(json.loads(planning.FILE.read_text()),out/"trace.sqlite")
planning.attach(db,catalog)
for relation,count in (("ma_trace",262),("ma_rtl",149),("ma_evidence",97),("ma_physical",100)):
    assert sql(f"select count(distinct ip_id) from {relation}").fetchone()[0]==count,relation
assert sql("select count(*) from ma_trace where role='proposed' and verification_state is not null").fetchone()[0]==0
assert sql("select count(*) from ma_trace where role='primary'").fetchone()[0]==200
assert sql("select count(*) from ma_evidence where plan='MA-READ-ECC' and ip_id='need/ecc'").fetchone()[0]==11
def one(query,params=()):
    return sql(query,params).fetchone()[0]
def records(name):
    with (out/name).open(encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f))
def cell(x):
    if isinstance(x,str) and x.startswith(('=','+','-','@','\t','\r')):
        return "'"+x
    return '' if x is None else str(x)

assert snapshot()==json.loads((HERE/'evidence.json').read_text())
assert not sql('PRAGMA foreign_key_check').fetchall()
assert one("PRAGMA integrity_check")=='ok'
page=json.loads((out/'index.html').read_text().split('id="data">')[1].split('</script>')[0])
sd=page['sdd']
for name in EXPORTS:
    c=sql('SELECT * FROM '+name)
    with (out/(name.replace('_','-')+'.csv')).open(encoding='utf-8-sig',newline='') as f:
        data=csv.reader(f)
        assert next(data)==[x[0] for x in c.description]
        assert sorted(data)==sorted([cell(v) for v in row] for row in c),name
for k,table,key,count in [('ard','sdd_ard','ard_id',7),('soc','sdd_soc','soc_id',22),
                          ('sub','sdd_subsystem','subsystem_id',49),('work','sdd_work','criterion_id',200),
                          ('stats','sdd_summary','node_id',78)]:
    assert sd[k]=={r[key]:dict(r) for r in sql('SELECT * FROM '+table)}
    assert len(sd[k])==count
for table in ['sdd_ard','sdd_soc','sdd_subsystem','sdd_ip']:
    assert one('SELECT count(approval) FROM '+table)==0
assert not one('SELECT count(external_task) FROM sdd_work')
assert one('SELECT count(*) FROM sdd_allocation WHERE role="shared"')==59
assert one("SELECT count(*) FROM sdd_input WHERE state='outside' AND input_name='PCIe'")==1
assert not one("SELECT count(*) FROM sdd_input_ard WHERE input_name='PCIe'")
assert all(sd['base'].get(k) for k in sd['ard'])
assert all(sd['refs'].get(k) for k in sd['soc'])
assert one("SELECT count(*) FROM sdd_proof")==sum(len(r) for r in sd['proof'].values())==658
assert one("SELECT count(*) FROM sdd_checks WHERE result='pass' AND test_id IS NULL")==0
assert one("SELECT count(DISTINCT ip_id) FROM sdd_pnr")==100
assert one("SELECT count(DISTINCT block) FROM sdd_pnr")==18
assert not one("""SELECT count(*) FROM sdd_pnr JOIN sdd_ip USING(ip_id)
    WHERE implementation_state NOT IN ('full','partial')""")
assert one("SELECT count(*) FROM sdd_issue WHERE issue_id='finding/own.2' AND criterion_id='nand/N30'")==2
assert one("SELECT count(DISTINCT ip_id) FROM sdd_impact WHERE reference='finding/own.2'")==3
assert one("SELECT count(DISTINCT ip_id) FROM sdd_impact WHERE reference='rtl/hbf/hbf_wr_pln.sv'")==6
assert one("SELECT count(*) FROM sdd_impact WHERE kind='file' AND reference='rtl/hbf/hbf_wr_ld.sv' AND ip_id='need/nand_cmd'")==1
parents={r['criterion_id']:dict(r) for r in sql('SELECT * FROM acceptance_criterion')}
for k,ips in sd['links'].items():
    assert ips==[r[0] for r in sql('SELECT subsystem_id FROM sdd_allocation WHERE criterion_id=? ORDER BY role,rowid',(k,))]
    assert len(ips)==len(set(ips)) and one("SELECT count(*) FROM sdd_path WHERE ip_id=? AND role='primary'",(k,))==1
assert set(sd['links'])==set(parents)
for k,stats in sd['stats'].items():
    ips={r[0] for r in sql('SELECT ip_id FROM sdd_path WHERE ard_id=? OR soc_id=? OR subsystem_id=?',(k,k,k))}
    assert stats['ip_count']==len(ips)>0
    hw=[parents[v] for v in ips if parents[v]['implementation_state']!='model']
    assert stats['hardware_count']==len(hw)
    assert stats['verified']==sum(r['verification_state']=='pass' for r in hw)
    assert stats['implemented']==sum(r['implementation_state']=='full' for r in hw)
review=records('sdd-review.csv')
assert len(review)==len({r['IP 요구사항 ID'] for r in review})==200
for r in review:
    k=r['IP 요구사항 ID']
    assert r['Subsystem ID']==sd['links'][k][0]
    assert r['검증 판정']==STATE[parents[k]['verification_state']] and not r['공식 승인']
ops=records('sdd-operations.csv')
assert len(ops)==len(sd['steps'])==one('SELECT count(*) FROM sdd_operation_path')==44
for row,t in zip(ops,sd['steps'],strict=True):
    v=sql('SELECT * FROM sdd_operation_path WHERE step_id=?',(row['ID'],)).fetchone()
    assert t['step_id']==row['ID'] and v['subsystem_id']==t['subsystem_id']==row['Subsystem ID']
    assert v['ip_id']==row['IP ID']==t['criterion_id'] and v['condition_id']==row['조건 ID']
    assert row['조건 판정']==STATE[v['condition_result']] and row['IP 검증']==STATE[v['ip_verdict']]
    assert not row['공식 승인']
    if v['condition_result']=='pass':
        assert row['참고 시험'] and 'model ·' not in row['참고 시험']
    if t['control_path']:
        assert v['excerpt']==t['excerpt'] and t['file_sha256']
pairs={r[0]:tuple(r[1:]) for r in sql("SELECT step_id,condition_id,condition_result,ip_verdict,soc_id FROM sdd_operation_path")}
assert pairs['W06']==('clause/write_order_2274','pass','gap','SOC-WRITE')
assert pairs['E01']==('clause/write_order_2274','pass','gap','SOC-ERASE')
assert pairs['R11'][1:3]==('blocked','blocked') and pairs['W01'][1]=='no test'
assert pairs['E06'][1]=='gap' and pairs['W10'][1]=='gap'
assert pairs['A01'][1:3]==('pass','pass')
assert one("SELECT count(*) FROM sdd_ard WHERE ard_id NOT IN (SELECT ard_id FROM sdd_ard_basis)")==0
print('PASS SDD hierarchy with 7 draft ARDs, 22 SoC requirements, 49 subsystem requirements, 200 primary and 59 shared IP allocations')
print('PASS 44 operating checks, 9 SDD CSVs, 658 proof links, source snapshots, impact, PnR isolation and no implied approval')
