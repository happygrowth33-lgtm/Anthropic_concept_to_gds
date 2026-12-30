PRAGMA foreign_keys=ON;
CREATE TABLE mapping(
 item_id TEXT PRIMARY KEY REFERENCES source_item(id),
 previous_parent TEXT REFERENCES trace(id),
 primary_id TEXT NOT NULL REFERENCES trace(id),
 origin TEXT NOT NULL CHECK(origin IN('added','prior','enriched','revised','split')),
 scope TEXT NOT NULL, proposed_role TEXT NOT NULL, proposed_check TEXT NOT NULL,
 source_text_sha256 TEXT NOT NULL, raw_first INTEGER, raw_last INTEGER,
 review_state TEXT NOT NULL DEFAULT 'pending' CHECK(review_state='pending'),
 CHECK((origin='added')=(previous_parent IS NULL))
);
CREATE TABLE mapping_link(
 item_id TEXT REFERENCES mapping, target_id TEXT REFERENCES trace, relation TEXT NOT NULL CHECK(relation IN ('primary','related')),
 PRIMARY KEY(item_id,target_id));
CREATE UNIQUE INDEX one_primary ON mapping_link(item_id) WHERE relation='primary';
CREATE INDEX target_lookup ON mapping_link(target_id);
CREATE TABLE source_anchor(
 item_id TEXT REFERENCES mapping, clause_id TEXT REFERENCES spec_locator, basis TEXT NOT NULL, PRIMARY KEY(item_id,clause_id));
CREATE TABLE target_topic(id TEXT PRIMARY KEY REFERENCES trace, category TEXT NOT NULL, limitation TEXT NOT NULL);
CREATE TABLE mapping_check(id TEXT PRIMARY KEY, topic_id TEXT REFERENCES target_topic, command TEXT NOT NULL,
 config TEXT, outcome TEXT NOT NULL, note TEXT NOT NULL, log_path TEXT NOT NULL, log_sha256 TEXT NOT NULL);
CREATE VIEW mapped_candidates AS
 SELECT r.id, r.domain, r.source,r.locator,r.page,r.section,r.text,m.origin,m.previous_parent,m.primary_id,t.title,t.domain AS parent_domain,
 m.scope,m.proposed_role,m.proposed_check,m.review_state,
 (select group_concat(target_id,' | ') from (select target_id from mapping_link where item_id=r.id and relation='related' order by target_id)) AS related_targets,
 t.evidence_state AS parent_state_only
 FROM review_queue r JOIN mapping m ON m.item_id=r.id JOIN trace t ON t.id=m.primary_id;
CREATE VIEW mapping_summary AS
 SELECT domain,origin,scope,parent_domain, count(*) AS candidates FROM mapped_candidates GROUP BY domain,origin,scope,parent_domain;
CREATE VIEW mapping_impact AS
 SELECT l.item_id,r.domain,r.locator,l.relation,l.target_id,a.path,a.role,a.locator AS artifact_locator,a.available
 FROM mapping_link l JOIN review_queue r ON r.id=l.item_id JOIN artifact a ON a.trace_id=l.target_id;
CREATE VIEW anchor_evidence AS
 SELECT a.item_id,a.basis,c.clause_id,c.statement,c.current_state AS clause_state_only,h.test_id,h.test_state,h.file,h.command,h.digest,h.result,h.matches_inputs
 FROM source_anchor a JOIN hbf_clause c USING(clause_id) LEFT JOIN hbf_test h ON h.clause_id=c.clause_id;
CREATE VIEW topic_evidence AS
 SELECT DISTINCT t.id AS topic_id,o.id AS test_id,o.name AS test_locator,o.current_state AS test_state,
 e.file,e.command,e.digest,e.result,e.matches_inputs FROM target_topic t JOIN artifact a ON t.id=a.trace_id
 JOIN object o ON o.type='test' AND o.name=a.locator JOIN evidence e ON e.test_id=o.id WHERE a.role='test' AND a.available=1;
CREATE TABLE item_observation(
 item_id TEXT PRIMARY KEY REFERENCES mapping(item_id), classification TEXT NOT NULL, observation TEXT NOT NULL, next_check TEXT NOT NULL);
CREATE TABLE item_reference(
 item_id TEXT REFERENCES item_observation(item_id), role TEXT NOT NULL, path TEXT NOT NULL, line_number INTEGER NOT NULL CHECK(line_number>0), PRIMARY KEY(item_id,role,path,line_number));
CREATE VIEW candidate_files AS
 SELECT l.item_id,
 max(CASE WHEN a.role='impl' AND a.available=1 AND a.path LIKE 'rtl/%.sv' THEN 1 ELSE 0 END) has_rtl,
 max(CASE WHEN a.role='test' AND a.available=1 THEN 1 ELSE 0 END) has_check,
 max(CASE WHEN a.role='results' AND a.available=1 THEN 1 ELSE 0 END) has_result
 FROM mapping_link l LEFT JOIN artifact a ON l.target_id=a.trace_id GROUP BY l.item_id;
CREATE VIEW candidate_file_summary AS
 SELECT s.domain,count(*) AS candidates,sum(f.has_rtl) AS rtl,sum(f.has_check) AS checks,sum(f.has_result) AS results,
 sum(f.has_rtl AND f.has_check AND f.has_result) AS all_three,
 sum(s.scope IN ('process','context')) AS process_or_context
 FROM mapped_candidates s JOIN candidate_files f ON s.id=f.item_id GROUP BY s.domain;
