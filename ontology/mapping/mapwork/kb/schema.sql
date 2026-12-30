-- FW references are navigation links. None of these tables grants acceptance.
CREATE TABLE fw_build (
  design_sha TEXT PRIMARY KEY, compiler TEXT, target TEXT, program_sha256 TEXT, rom_hex_sha256 TEXT,
  program_bytes INTEGER, boot_bytes INTEGER, box_bytes INTEGER, table_bytes INTEGER,
  fault_bytes INTEGER, verilator TEXT, bench_sha256 TEXT
);
CREATE TABLE fw_source(path TEXT PRIMARY KEY, sha256 TEXT NOT NULL);
CREATE TABLE fw_constant(symbol TEXT PRIMARY KEY, value INTEGER NOT NULL);
CREATE TABLE fw_register(
  symbol TEXT PRIMARY KEY, space TEXT NOT NULL, address INTEGER NOT NULL, location TEXT NOT NULL,
  stride TEXT, size_bytes INTEGER NOT NULL, access TEXT NOT NULL, reset_value TEXT,
  effect TEXT NOT NULL, caution TEXT, source TEXT NOT NULL, declaration TEXT,
  ip_id TEXT NOT NULL REFERENCES acceptance_criterion(criterion_id), spec_line INTEGER
);
CREATE TABLE fw_field(
  symbol TEXT REFERENCES fw_register, name TEXT, hi INTEGER, lo INTEGER, access TEXT,
  reset_value TEXT, meaning TEXT, spec_line INTEGER, PRIMARY KEY(symbol,name),
  CHECK(hi>=lo AND lo>=0)
);
CREATE TABLE fw_guide(id TEXT PRIMARY KEY, title TEXT, summary TEXT, sources TEXT);
CREATE TABLE fw_step(guide TEXT REFERENCES fw_guide, seq INTEGER, title TEXT, instruction TEXT, source TEXT, PRIMARY KEY(guide,seq));
CREATE TABLE fw_api(symbol TEXT PRIMARY KEY REFERENCES fw_constant, family TEXT, title TEXT, detail TEXT, source TEXT, guide TEXT REFERENCES fw_guide);
CREATE TABLE fw_response(
  operation TEXT, status INTEGER, meaning TEXT, ip_id TEXT REFERENCES acceptance_criterion(criterion_id),
  PRIMARY KEY(operation,status)
);
CREATE TABLE fw_requirement(guide TEXT REFERENCES fw_guide, ip_id TEXT REFERENCES acceptance_criterion(criterion_id), PRIMARY KEY(guide,ip_id));
CREATE TABLE fw_reference(guide TEXT REFERENCES fw_guide, symbol TEXT REFERENCES fw_register, PRIMARY KEY(guide,symbol));
CREATE TABLE fw_test(id TEXT PRIMARY KEY, target TEXT, seed INTEGER, passed INTEGER CHECK(passed IN (0,1)), observation TEXT, source TEXT, artifact_sha256 TEXT);
CREATE TABLE fw_evidence(guide TEXT REFERENCES fw_guide, test TEXT REFERENCES fw_test, PRIMARY KEY(guide,test));
CREATE TABLE soc_package_run(
  suite TEXT, model TEXT, seed INTEGER, compute_phy TEXT, passed INTEGER, stacks INTEGER, channels_per_stack INTEGER,
  pages_read INTEGER, beats_checked INTEGER, values_checked INTEGER, program_sha256 TEXT,
  log_sha256 TEXT, source TEXT REFERENCES fw_source, PRIMARY KEY(suite,model,seed,compute_phy)
);
CREATE VIEW soc_progress AS
SELECT s.*,sum(implementation_state='partial') AS partial,sum(implementation_state='unknown') AS unconfirmed,
       sum(implementation_state='absent') AS absent,sum(implementation_state='deferred') AS deferred,
       sum(verification_state='blocked') AS blocked,sum(verification_state='gap') AS gaps,
       count(approval) AS approvals
FROM acceptance_scope s JOIN acceptance_criterion c ON c.domain=s.domain AND c.implementation_state<>'model'
WHERE scope='hardware' GROUP BY s.domain;
CREATE VIEW fw_trace AS
SELECT g.id AS guide,g.title AS task,p.* FROM fw_guide g JOIN fw_requirement m ON m.guide=g.id
JOIN sdd_path p ON p.ip_id=m.ip_id WHERE p.role='primary';
CREATE VIEW fw_register_status AS
SELECT f.*,p.ard_id,p.soc_id,p.subsystem_id,p.implementation_state,p.verification_state,p.next_action
FROM fw_register f JOIN sdd_path p ON f.ip_id=p.ip_id WHERE p.role='primary';
CREATE VIEW fw_api_values AS SELECT a.*,c.value FROM fw_api a JOIN fw_constant c USING(symbol);
-- A single searchable index. Targets are dashboard bookmarks, not coverage claims.
CREATE VIEW soc_knowledge(kind,target,label,body) AS
SELECT 'IP','sdd/'||ip_id,ip_id||' · '||title,
       ard_id||' '||ard||' '||soc_id||' '||soc||' '||subsystem_id||' '||subsystem||' '||
       requirement||' '||verification_state||' '||coalesce(decision_reason,'')||' '||next_action
FROM sdd_path WHERE role='primary'
UNION ALL
SELECT '절차','fw/'||s.guide,g.title||' · '||s.title,s.instruction||' '||s.source
FROM fw_step s JOIN fw_guide g ON g.id=s.guide
UNION ALL
SELECT 'FW','fw/'||guide,symbol||' · '||title,detail||' '||source FROM fw_api
UNION ALL
SELECT '주소','reg/'||symbol,symbol||' · '||location,space||' '||effect||' '||ip_id||' '||source FROM fw_register
UNION ALL
SELECT '필드','reg/'||symbol,symbol||'.'||name,coalesce(meaning,'') FROM fw_field
UNION ALL
SELECT 'HBF','sdd/'||ip_id,operation||' '||printf('0x%X',status),meaning||' '||ip_id FROM fw_response
UNION ALL
SELECT '시험','fw/'||e.guide,t.id||' · '||g.title,t.target||' '||t.observation||' '||t.source
FROM fw_evidence e JOIN fw_test t ON t.id=e.test JOIN fw_guide g ON g.id=e.guide;
