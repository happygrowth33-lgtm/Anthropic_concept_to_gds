PRAGMA foreign_keys=ON;
CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE object (id TEXT PRIMARY KEY, type TEXT NOT NULL, name TEXT, saved_state TEXT, current_state TEXT, data TEXT NOT NULL);
CREATE TABLE edge (src TEXT REFERENCES object, relation TEXT NOT NULL, dst TEXT REFERENCES object);
CREATE INDEX outgoing ON edge(src,relation);
CREATE INDEX incoming ON edge(dst,relation);
CREATE TABLE trace (id TEXT PRIMARY KEY, domain TEXT NOT NULL, title TEXT NOT NULL, spec_ref TEXT, source TEXT NOT NULL, requirement TEXT, evidence_state TEXT, saved_state TEXT, implementation TEXT, gap TEXT, provenance TEXT NOT NULL, acceptance TEXT CHECK(acceptance IS NULL));
CREATE TABLE artifact (trace_id TEXT REFERENCES trace, role TEXT, path TEXT, locator TEXT, available INTEGER, PRIMARY KEY(trace_id,role,locator));
CREATE INDEX lookup ON artifact(path);
CREATE TABLE related (src TEXT REFERENCES trace, dst TEXT REFERENCES trace, provenance TEXT NOT NULL, PRIMARY KEY(src,dst));
CREATE TABLE evidence (test_id TEXT REFERENCES object, file TEXT, command TEXT, digest TEXT, ran_at TEXT, result TEXT, matches_inputs INTEGER);
CREATE TABLE scenario (trace_id TEXT REFERENCES trace, row_index INTEGER, file TEXT, data TEXT, passed INTEGER, PRIMARY KEY(trace_id,row_index));
CREATE TABLE local_check (id TEXT PRIMARY KEY, scope TEXT, log TEXT);
CREATE TABLE check_link (trace_id TEXT REFERENCES trace, check_id TEXT REFERENCES local_check, PRIMARY KEY(trace_id,check_id));
CREATE VIEW changed AS SELECT id,type,name,saved_state,current_state FROM object WHERE saved_state IS NOT current_state;
CREATE VIEW summary AS SELECT domain,evidence_state,count(*) AS n FROM trace GROUP BY domain,evidence_state;
CREATE VIEW requirements AS SELECT * FROM trace WHERE domain IN ('HBF','NPU');
CREATE VIEW hbf_clause AS
 SELECT e.dst AS requirement_id,e.src AS clause_id, c.name,c.current_state,c.saved_state,json_extract(c.data,'$.section') AS section,json_extract(c.data,'$.line') AS spec_line,json_extract(c.data,'$.text') AS statement,json_extract(c.data,'$.missing_test') AS warning
 FROM edge e JOIN object c ON c.id=e.src WHERE e.relation='belongs_to' AND c.type='clause';
CREATE VIEW hbf_test AS
 SELECT c.requirement_id,c.clause_id,c.current_state AS clause_state,t.id AS test_id,t.current_state AS test_state,r.file,r.command,r.digest,r.result,r.matches_inputs
 FROM hbf_clause c LEFT JOIN edge e ON c.clause_id=e.src AND e.relation='tested_by' LEFT JOIN object t ON t.id=e.dst LEFT JOIN evidence r ON r.test_id=t.id;
CREATE VIEW hbf_issue AS
 SELECT c.requirement_id,c.clause_id,e.src AS issue_id,json_extract(f.data,'$.text') AS issue,json_extract(f.data,'$.until') AS required_tests
 FROM hbf_clause c JOIN edge e ON c.clause_id=e.dst AND e.relation='breaks' JOIN object f ON e.src=f.id WHERE f.current_state='open';
CREATE VIEW file_impact AS
 SELECT DISTINCT a.path,a.role,r.domain,r.id,r.title,r.evidence_state,r.provenance FROM artifact a JOIN trace r ON a.trace_id=r.id;
CREATE VIEW target_metric AS
 SELECT e.dst AS target_id,e.relation,o.id AS metric,o.current_state,json_extract(o.data,'$.value') AS value,json_extract(o.data,'$.unit') AS unit,json_extract(o.data,'$.file') AS file
 FROM object o JOIN edge e ON e.src=o.id WHERE o.type='metric' AND e.relation IN ('measures','compares');
CREATE TABLE source_item (id TEXT PRIMARY KEY, domain TEXT NOT NULL, source TEXT, locator TEXT, page INTEGER, section TEXT, context TEXT, text TEXT NOT NULL, mode TEXT NOT NULL, disposition TEXT NOT NULL, duplicate_of TEXT, proposed_parent TEXT REFERENCES trace, mapping TEXT, proposed_method TEXT, note TEXT);
CREATE INDEX source_parent ON source_item(proposed_parent);
CREATE VIEW review_queue AS SELECT * FROM source_item WHERE disposition='candidate';
CREATE TABLE pdf_page (page INTEGER PRIMARY KEY,last_heading TEXT,table_fragments INTEGER,table_rows INTEGER,paragraphs INTEGER,units INTEGER);
CREATE TABLE pdf_index (kind TEXT, num INTEGER,title TEXT, page INTEGER REFERENCES pdf_page, PRIMARY KEY(kind,num));
CREATE TABLE paper (domain TEXT,path TEXT PRIMARY KEY,lines INTEGER,units INTEGER);
CREATE TABLE spec_locator (clause_id TEXT PRIMARY KEY REFERENCES object, page INTEGER REFERENCES pdf_page, raw_text_line INTEGER);
CREATE TABLE local_change (object_id TEXT PRIMARY KEY REFERENCES object, before TEXT, after TEXT, command TEXT, digest TEXT);
CREATE TABLE action_review (id TEXT PRIMARY KEY, trigger_object TEXT, test_or_action TEXT, proposed_role TEXT, state TEXT, closure TEXT);
CREATE VIEW candidate_impact AS
 SELECT s.id, s.domain, s.section, s.text,s.proposed_parent,s.mapping,a.path,a.role
 FROM review_queue s LEFT JOIN artifact a ON a.trace_id=s.proposed_parent;
