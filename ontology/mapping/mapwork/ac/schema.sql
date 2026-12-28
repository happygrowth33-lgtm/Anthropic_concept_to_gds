-- Design review + evidence overlay. The release authority is not connected.
CREATE TABLE acceptance_criterion(
 criterion_id TEXT PRIMARY KEY,
 domain TEXT NOT NULL CHECK(domain IN ('HBF','NPU','UCIe')),
 trace_id TEXT NOT NULL REFERENCES trace(id),
 title TEXT NOT NULL, source_ref TEXT NOT NULL,
 clause_id TEXT REFERENCES spec_locator(clause_id), item_id TEXT REFERENCES source_item(id),
 criterion TEXT NOT NULL CHECK(length(criterion)>0), observation TEXT NOT NULL,
 implementation_state TEXT NOT NULL CHECK(implementation_state IN ('full','partial','deferred','model','absent','unknown')),
 verification_state TEXT NOT NULL CHECK(verification_state IN ('pass','blocked','deferred','gap','failed')),
 decision_reason TEXT NOT NULL, approval TEXT DEFAULT NULL CHECK(approval IS NULL),
 CHECK(implementation_state<>'model' OR criterion_id='npu/R8'),
 CHECK(verification_state<>'pass' OR implementation_state IN ('full','model'))
);
CREATE TABLE acceptance_source(
 criterion_id TEXT REFERENCES acceptance_criterion, path TEXT, line_number INTEGER CHECK(line_number>0),
 excerpt TEXT NOT NULL, file_sha256 TEXT NOT NULL, PRIMARY KEY(criterion_id,path,line_number));
CREATE TABLE acceptance_item(
 criterion_id TEXT REFERENCES acceptance_criterion, condition_id TEXT, statement TEXT NOT NULL,
 previous_state TEXT NOT NULL, result TEXT NOT NULL, basis TEXT NOT NULL,
 PRIMARY KEY(criterion_id,condition_id));
CREATE TABLE acceptance_run(
 run_id TEXT PRIMARY KEY, path TEXT NOT NULL, sha256 TEXT NOT NULL, command TEXT NOT NULL, inputs TEXT NOT NULL);
CREATE TABLE acceptance_probe(
 criterion_id TEXT, condition_id TEXT, run_id TEXT REFERENCES acceptance_run, test_id TEXT, outcome TEXT NOT NULL,
 measured REAL, minimum REAL, PRIMARY KEY(criterion_id,condition_id,run_id,test_id),
 FOREIGN KEY(criterion_id,condition_id) REFERENCES acceptance_item);
CREATE VIEW acceptance_summary AS
 SELECT domain, count(*) total,
 sum(implementation_state='full') implemented,
 sum(implementation_state='partial') partial,
 sum(implementation_state='deferred') deferred,
 sum(implementation_state='model') model,
 sum(verification_state='pass') verified,
 sum(verification_state='pass' AND implementation_state='full') verified_hw,
 sum(verification_state='blocked') blocked, count(approval) approved,
 round(100.0*sum(implementation_state='full')/count(*),1) implementation_pct,
 round(100.0*sum(verification_state='pass')/count(*),1) verification_pct
 FROM acceptance_criterion GROUP BY domain;
CREATE VIEW acceptance_scope AS
 SELECT domain,scope,count(*) total,sum(implementation_state='full') implemented,
 sum(verification_state='pass') verified,
 round(100.0*sum(implementation_state='full')/count(*),1) implementation_pct,
 round(100.0*sum(verification_state='pass')/count(*),1) verification_pct FROM (
 SELECT *, 'all' scope FROM acceptance_criterion UNION ALL
 SELECT *, 'hardware' scope FROM acceptance_criterion WHERE implementation_state<>'model' UNION ALL
 SELECT *, 'active' scope FROM acceptance_criterion WHERE implementation_state<>'deferred'
 ) GROUP BY domain,scope;
-- These are navigational links. No decision is inherited by the candidate.
CREATE VIEW candidate_criteria AS
 SELECT m.item_id, a.criterion_id, m.relation FROM mapping_link m
 JOIN acceptance_criterion a ON a.criterion_id=m.target_id
 UNION SELECT s.item_id,a.criterion_id,'anchor' FROM source_anchor s
 JOIN acceptance_criterion a ON a.clause_id=s.clause_id AND (a.item_id IS NULL OR a.item_id=s.item_id);

-- Direct and shared evidence. A passed supporting probe can coexist with a blocked
-- requirement. The criterion row always contains the effective decision.
CREATE VIEW acceptance_evidence AS
 SELECT p.criterion_id,p.condition_id,p.criterion_id AS evaluated_under,p.run_id,p.test_id,p.outcome,
        r.path,r.command,r.inputs,p.measured,p.minimum
 FROM acceptance_probe p JOIN acceptance_run r USING(run_id)
 UNION ALL
 SELECT DISTINCT t.requirement_id,t.clause_id,t.requirement_id,'baseline',t.test_id,'pass',
        t.file,t.command,t.digest,NULL,NULL FROM hbf_test t
 WHERE t.clause_state='tested' AND t.matches_inputs=1 AND t.result='passed' AND t.test_state='ok'
 UNION ALL
 SELECT a.trace_id,a.clause_id,p.criterion_id,p.run_id,p.test_id,p.outcome,
        r.path,r.command,r.inputs,p.measured,p.minimum
 FROM acceptance_probe p JOIN acceptance_run r USING(run_id) JOIN acceptance_criterion a USING(criterion_id)
 WHERE a.domain='UCIe';
CREATE VIEW candidate_review AS
 SELECT m.id AS item_id,m.domain,m.scope,m.proposed_check,m.review_state,
        (SELECT group_concat(criterion_id,' ') FROM (
             SELECT DISTINCT c.criterion_id FROM candidate_criteria c
             WHERE c.item_id=m.id ORDER BY c.criterion_id)) AS related_criteria
 FROM mapped_candidates m;
