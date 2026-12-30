-- sqlite3 trace.sqlite < queries.sql
.headers on
.mode column
SELECT domain, evidence_state, n FROM summary WHERE domain IN ('HBF','NPU');
SELECT * FROM changed WHERE type='need';
SELECT requirement_id,clause_id,issue_id FROM hbf_issue ORDER BY issue_id;
SELECT DISTINCT requirement_id,clause_id,test_id,file,result,matches_inputs FROM hbf_test
 WHERE requirement_id='need/channels' AND file IS NOT NULL LIMIT 10;
SELECT path,domain,id,title,evidence_state FROM file_impact WHERE path LIKE '%ucie_adapter.sv' AND domain='HBF';
SELECT role, locator,available FROM artifact WHERE trace_id='npu/R3';
SELECT json_extract(data,'$.model') AS model,json_extract(data,'$.phy') AS compute_phy, json_extract(data,'$.seed') AS seed, passed FROM scenario WHERE trace_id='pkg/integrated';
SELECT * FROM target_metric WHERE target_id='fp8_rate';
