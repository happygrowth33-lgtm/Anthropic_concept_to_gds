-- Four management levels. Sources, checks, work and layout evidence are not extra levels.
CREATE TABLE sdd_ard(
 ard_id TEXT PRIMARY KEY, title TEXT NOT NULL, intent TEXT NOT NULL, approval TEXT CHECK(approval IS NULL));
CREATE TABLE sdd_ard_basis(
 ard_id TEXT REFERENCES sdd_ard, object_id TEXT REFERENCES object, line_number INTEGER NOT NULL,
 PRIMARY KEY(ard_id,object_id));
CREATE TABLE sdd_input(
 input_name TEXT PRIMARY KEY, state TEXT NOT NULL CHECK(state IN ('reference','outside')),
 note TEXT NOT NULL, locator TEXT NOT NULL, excerpt TEXT NOT NULL);
CREATE TABLE sdd_input_ard(
 input_name TEXT REFERENCES sdd_input, ard_id TEXT REFERENCES sdd_ard, PRIMARY KEY(input_name,ard_id));
CREATE TABLE sdd_soc(
 soc_id TEXT PRIMARY KEY, ard_id TEXT NOT NULL REFERENCES sdd_ard, title TEXT NOT NULL,
 requirement TEXT NOT NULL, approval TEXT CHECK(approval IS NULL));
CREATE TABLE sdd_soc_basis(
 soc_id TEXT REFERENCES sdd_soc, source_id TEXT REFERENCES source_item, PRIMARY KEY(soc_id,source_id));
CREATE TABLE sdd_subsystem(
 subsystem_id TEXT PRIMARY KEY, soc_id TEXT NOT NULL REFERENCES sdd_soc, title TEXT NOT NULL,
 requirement TEXT NOT NULL, planned_target TEXT NOT NULL, approval TEXT CHECK(approval IS NULL));
-- Use one stable IP key and one evaluation across all allocations.
CREATE TABLE sdd_allocation(
 subsystem_id TEXT REFERENCES sdd_subsystem, criterion_id TEXT REFERENCES acceptance_criterion,
 role TEXT NOT NULL CHECK(role IN ('primary','shared')), PRIMARY KEY(subsystem_id,criterion_id));
CREATE UNIQUE INDEX sdd_one_primary ON sdd_allocation(criterion_id) WHERE role='primary';
CREATE TABLE sdd_work(
 criterion_id TEXT PRIMARY KEY REFERENCES acceptance_criterion, proposed_owner TEXT NOT NULL,
 activity TEXT NOT NULL, next_action TEXT NOT NULL, verification_plan TEXT NOT NULL,
 external_task TEXT CHECK(external_task IS NULL));
CREATE TABLE sdd_layout(
 block TEXT PRIMARY KEY, line_number INTEGER NOT NULL, stage TEXT NOT NULL, cells TEXT,
 clock_mhz TEXT, violations TEXT, run_name TEXT);
CREATE TABLE sdd_layout_link(
 criterion_id TEXT REFERENCES acceptance_criterion, source_path TEXT, block TEXT REFERENCES sdd_layout,
 relation TEXT NOT NULL CHECK(relation IN ('block','enclosing')), PRIMARY KEY(criterion_id,source_path,block));
CREATE TABLE sdd_step(
 step_id TEXT PRIMARY KEY, operation TEXT NOT NULL, stage TEXT NOT NULL,
 criterion_id TEXT NOT NULL, condition_id TEXT NOT NULL, check_text TEXT NOT NULL,
 control_path TEXT, line_number INTEGER, excerpt TEXT, file_sha256 TEXT,
 FOREIGN KEY(criterion_id,condition_id) REFERENCES acceptance_item);
CREATE VIEW sdd_ip AS
 SELECT a.criterion_id AS ip_id,a.domain,a.title,a.criterion AS requirement,a.source_ref,
 a.implementation_state,a.verification_state,a.decision_reason,a.approval,
 w.proposed_owner,w.activity,w.next_action,w.verification_plan,w.external_task
 FROM acceptance_criterion a JOIN sdd_work w USING(criterion_id);
CREATE VIEW sdd_path AS
 SELECT a.ard_id,a.title AS ard,a.intent,s.soc_id,s.title AS soc,s.requirement AS soc_requirement,
 b.subsystem_id,b.title AS subsystem,b.requirement AS subsystem_requirement,b.planned_target,
 l.role,i.* FROM sdd_ard a JOIN sdd_soc s USING(ard_id) JOIN sdd_subsystem b USING(soc_id)
 JOIN sdd_allocation l USING(subsystem_id) JOIN sdd_ip i ON l.criterion_id=i.ip_id;
-- Count each IP once at each node. Coverage describes the allocated checks, never approval.
CREATE VIEW sdd_membership AS
 SELECT ard_id AS node_id,ip_id FROM sdd_path UNION
 SELECT soc_id,ip_id FROM sdd_path UNION SELECT subsystem_id,ip_id FROM sdd_path;
CREATE VIEW sdd_summary AS
 SELECT node_id,count(*) AS ip_count,
 sum(implementation_state<>'model') AS hardware_count,
 sum(implementation_state='full') AS implemented,
 sum(verification_state='pass' AND implementation_state='full') AS verified,
 sum(implementation_state='model') AS model_only,
 sum(verification_state='blocked') AS blocked,count(approval) AS approved
 FROM sdd_membership JOIN sdd_ip USING(ip_id) GROUP BY node_id;
CREATE VIEW sdd_issue AS
 SELECT a.criterion_id,a.condition_id,h.issue_id,h.issue,h.required_tests
 FROM acceptance_item a JOIN hbf_issue h ON a.condition_id=h.clause_id WHERE a.result='blocked';
CREATE VIEW sdd_proof AS
 SELECT e.criterion_id,e.condition_id,e.evaluated_under,e.run_id,e.test_id,e.outcome,
 coalesce(q.scope,CASE e.run_id WHEN 'chain' THEN 'model' WHEN 'baseline' THEN 'stored' ELSE 'rtl' END) AS scope,
 e.path,e.command,e.inputs,e.measured,e.minimum,r.sha256
 FROM acceptance_evidence e LEFT JOIN qualification_run q USING(run_id)
 LEFT JOIN acceptance_run r USING(run_id);
CREATE VIEW sdd_checks AS
 SELECT i.criterion_id AS ip_id,i.condition_id,i.statement,i.result,i.basis,
 p.evaluated_under,p.run_id,p.test_id,p.outcome,p.scope,p.path,p.command,p.inputs,p.measured,p.minimum,p.sha256,
 b.issue_id,b.required_tests FROM acceptance_item i LEFT JOIN sdd_proof p USING(criterion_id,condition_id)
 LEFT JOIN sdd_issue b USING(criterion_id,condition_id);
CREATE VIEW sdd_operation_trace AS
 SELECT t.step_id,t.operation,t.stage,t.check_text,t.criterion_id AS ip_id,t.condition_id,
 i.result AS condition_result,a.implementation_state,a.verification_state AS ip_verdict,a.approval,
 t.control_path,t.line_number,t.excerpt,t.file_sha256,w.proposed_owner,w.next_action
 FROM sdd_step t JOIN acceptance_item i USING(criterion_id,condition_id)
 JOIN acceptance_criterion a USING(criterion_id) JOIN sdd_work w USING(criterion_id);
-- Prefer the shared allocation for this operation if present. A cross-domain step keeps its own primary parent.
CREATE VIEW sdd_operation_path AS
 SELECT t.*,p.ard_id,p.soc_id,p.subsystem_id,p.role FROM sdd_operation_trace t
 JOIN sdd_path p USING(ip_id)
 WHERE p.subsystem_id=coalesce((SELECT min(x.subsystem_id) FROM sdd_path x WHERE x.ip_id=t.ip_id
   AND x.soc_id=CASE t.operation WHEN 'Read' THEN 'SOC-READ' WHEN 'Write' THEN 'SOC-WRITE' ELSE 'SOC-ERASE' END),
   (SELECT y.subsystem_id FROM sdd_path y WHERE y.ip_id=t.ip_id AND y.role='primary'));
CREATE VIEW sdd_pnr AS
 SELECT l.criterion_id AS ip_id,l.source_path,l.relation,d.* FROM sdd_layout_link l JOIN sdd_layout d USING(block);
CREATE VIEW sdd_impact AS
 SELECT 'source' AS kind,b.source_id AS reference,m.ip_id FROM sdd_soc_basis b JOIN sdd_membership m ON b.soc_id=m.node_id
 UNION SELECT 'input',b.input_name,m.ip_id FROM sdd_input_ard b JOIN sdd_membership m ON b.ard_id=m.node_id
 UNION SELECT 'objective',b.object_id,m.ip_id FROM sdd_ard_basis b JOIN sdd_membership m ON b.ard_id=m.node_id
 UNION SELECT 'citation',reference,criterion_id FROM qualification_reference
 UNION SELECT 'mapped',item_id,criterion_id FROM candidate_criteria
 UNION SELECT 'condition',condition_id,criterion_id FROM acceptance_item
 UNION SELECT 'file',path,criterion_id FROM acceptance_source
 UNION SELECT 'file',control_path,criterion_id FROM sdd_step WHERE control_path IS NOT NULL
 UNION SELECT 'test',test_id,criterion_id FROM sdd_proof
 UNION SELECT 'run',run_id,criterion_id FROM sdd_proof
 UNION SELECT 'issue',issue_id,criterion_id FROM sdd_issue
 UNION SELECT 'layout',block,ip_id FROM sdd_pnr
 UNION SELECT 'requirement',node_id,ip_id FROM sdd_membership
 UNION SELECT 'requirement',ip_id,ip_id FROM sdd_ip;
