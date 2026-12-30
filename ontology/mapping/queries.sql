-- 1. 분야별 주 연결 현황과 자료 종류별 존재 여부
SELECT * FROM candidate_file_summary;
SELECT domain,origin,count(*) AS n FROM mapped_candidates GROUP BY domain,origin ORDER BY domain,origin;
-- 2. 이번에 추가한 연결과 검토 주제
SELECT m.domain,m.id,m.primary_id,m.title,m.scope,m.proposed_role,m.proposed_check
FROM mapped_candidates m WHERE origin='added' ORDER BY m.id;
-- 3. 특정 문장의 시험명·명령·서명. 판정은 기존 문장에만 해당한다.
SELECT * FROM anchor_evidence WHERE item_id='HBF07.p015.b05.s01';
-- 4. RTL 또는 점검 파일에서 원문으로 역추적
SELECT DISTINCT i.item_id,i.relation,i.target_id,s.source,s.locator,s.text
FROM mapping_impact i JOIN review_queue s ON s.id=i.item_id
WHERE i.path='tb/soc/ref/test_tags.py' AND i.available=1;
-- 5. 상호운용성 관련 관찰과 정확한 파일 위치
SELECT o.item_id,o.observation,o.next_check,r.role,r.path,r.line_number
FROM item_observation o JOIN item_reference r USING(item_id)
WHERE o.item_id LIKE 'HBF07.p078.%' ORDER BY 1,4,5,6;
-- 6. 운영 지침과 참고 문구를 빼고 자료가 일부 없는 후보만 검토
SELECT s.id,s.domain,s.primary_id,s.scope,s.proposed_role,f.has_rtl,f.has_check,f.has_result
FROM mapped_candidates s JOIN candidate_files f ON s.id=f.item_id
WHERE s.scope NOT IN ('process','context') AND NOT(f.has_rtl AND f.has_check AND f.has_result);
-- 7. 그룹 번호 시험의 실행 결과
SELECT * FROM mapping_check;
-- 8. 현재 소스와 맞는 시험이 있는지 확인한다. trace.acceptance와 구분한다.
SELECT * FROM topic_evidence WHERE topic_id='contract/read_cache';
-- 9. 대시보드 분자와 분모. NPU는 모델 전용 R8을 분리한다.
SELECT * FROM acceptance_scope WHERE scope='hardware' ORDER BY domain;
SELECT * FROM acceptance_summary ORDER BY domain;
-- 10. 검증 전체가 끝나지 않은 구현 경로와 차단 사유
SELECT criterion_id,criterion,verification_state,decision_reason FROM acceptance_criterion
WHERE implementation_state='full' AND verification_state<>'pass' ORDER BY domain,criterion_id;
-- 11. 조건, 구현 위치, 근거, 유효 판정은 별개다.
SELECT * FROM acceptance_source WHERE criterion_id='ucie/995';
SELECT * FROM acceptance_item WHERE criterion_id='need/ucie';
SELECT * FROM acceptance_evidence WHERE criterion_id IN ('ucie/995','npu/R8');
-- 12. 매핑된 후보에 상위 판정을 복사하지 않는다.
SELECT domain,count(*),count(related_criteria) FROM candidate_review GROUP BY domain;
SELECT * FROM candidate_review WHERE item_id='HBF07.p078.b12.s01';
-- 13. 신규 검토 항목의 출처, 우선순위 및 충족 현황
SELECT * FROM qualification_summary ORDER BY domain,family,origin,priority;
SELECT criterion_id,title,criterion,verification_method,proposed_owner,decision_reason
FROM requirement_register WHERE priority='P0' AND verification_state<>'pass' ORDER BY criterion_id;
-- 14. 원문, 상위 기능과 열린 차단 사유
SELECT * FROM qualification_reference WHERE criterion_id IN ('nand/N40','tsv/T11','tsv/T16','sys/S31');
SELECT * FROM qualification_parent WHERE criterion_id='tsv/T16';
SELECT * FROM acceptance_item WHERE criterion_id='nand/N30';
-- 15. 모델 시험이 하드웨어 충족으로 잘못 계산된 경우를 찾는다. 기대 결과는 0행이다.
SELECT DISTINCT criterion_id,e.run_id FROM acceptance_criterion
JOIN acceptance_evidence e USING(criterion_id) JOIN qualification_run r USING(run_id)
WHERE r.scope='model' AND verification_state='pass';
-- 16. ARD → SoC Spec (Requirement) → Subsystem → IP. 같은 IP에 주관과 공유 할당이 있을 수 있다.
SELECT ard_id,soc_id,subsystem_id,role,ip_id,title,implementation_state,verification_state,approval
FROM sdd_path WHERE ip_id='need/write_order' ORDER BY role;
-- 17. 페이지 0 쓰기와 자동 소거가 참조하는 동일한 조건과 실행 근거
SELECT t.step_id,t.soc_id,t.subsystem_id,t.ip_id,t.condition_id,t.condition_result,
       t.ip_verdict,c.scope,c.run_id,c.test_id,c.outcome,c.path,c.command
FROM sdd_operation_path t LEFT JOIN sdd_checks c USING(ip_id,condition_id)
WHERE t.step_id IN ('W06','E01','E06','R11','W01') ORDER BY 1,9,10;
-- 18. 모듈 변경이나 미해결 결함에서 영향받는 모든 상위 항목까지 거꾸로 추적
SELECT DISTINCT i.reference,p.ard_id,p.soc_id,p.subsystem_id,p.ip_id,p.proposed_owner,p.next_action
FROM sdd_impact i JOIN sdd_path p USING(ip_id)
WHERE i.reference IN ('rtl/hbf/hbf_wr_pln.sv','finding/own.2') ORDER BY 1,2,3,4,5;
-- 19. 배치·배선 단계와 기능 검증 및 공식 승인 분리
SELECT p.ip_id,p.block,p.relation,p.stage,p.run_name,p.violations,i.verification_state,i.approval
FROM sdd_pnr p JOIN sdd_ip i USING(ip_id) WHERE i.ip_id IN ('need/read_sizes','need/write_order');
-- 20. 모델을 별도 집계하고 각 상위 항목 안에서는 공통 IP 요구사항을 한 번만 센다.
SELECT * FROM sdd_summary WHERE node_id IN ('ARD-DATA','SOC-READ','SOC-WRITE','SOC-ERASE');
SELECT * FROM sdd_input;

-- 20. SoC 현황. 모델 전용 항목을 빼고 미채택 항목은 포함한다.
SELECT domain,total,implemented,implementation_pct,verified,verification_pct,
       partial,absent,unconfirmed,blocked,gaps,deferred FROM soc_progress ORDER BY domain;
SELECT domain,ip_id,title,decision_reason,proposed_owner,next_action FROM sdd_path
 WHERE role='primary' AND verification_state='blocked' ORDER BY domain,ip_id;

-- 21. 주소와 비트 필드 탐색. CPU 절대 주소, HBF 오프셋, 구조체 내부 위치를 구분한다.
SELECT space,symbol,location,stride,access,reset_value,effect,caution,source,ip_id,verification_state
 FROM fw_register_status WHERE symbol IN ('box.cmd','box.done','DMA_DONE','DMA_ERR_PAGE','DMA_ERR_CODE','BUCC','VOLT_OK');
SELECT symbol,hi,lo,name,access,reset_value,meaning FROM fw_field
 WHERE symbol IN ('DMA_DONE','BUCC') ORDER BY symbol,hi DESC;

-- 22. HBF 응답과 FW 반환 코드에는 서로 다른 값 체계를 사용한다.
SELECT * FROM fw_response WHERE status=7;
SELECT symbol,value,title,detail,source,guide FROM fw_api_values WHERE symbol IN ('CMD_LOAD','E_FLASH','E_DMA');
SELECT seq,title,instruction,source FROM fw_step WHERE guide='dma' ORDER BY seq;

-- 23. FW 업무별 주관 경로, 관련 시험, 미해결 항목과 다음 조치
SELECT guide,ard_id,soc_id,subsystem_id,ip_id,implementation_state,verification_state,next_action
 FROM fw_trace WHERE guide IN ('read','write','erase','dma') ORDER BY guide,ip_id;
SELECT e.guide,t.target,t.id,t.seed,t.passed,t.observation FROM fw_evidence e
 JOIN fw_test t ON e.test=t.id WHERE e.guide='dma';
SELECT g.id,g.title FROM fw_guide g WHERE NOT EXISTS
 (SELECT 1 FROM fw_evidence e WHERE e.guide=g.id);

-- 24. 설계와 펌웨어 식별 및 패키지 시험 형상별 기록
SELECT * FROM fw_build;
SELECT suite,model,seed,compute_phy,stacks,channels_per_stack,passed,values_checked,source
 FROM soc_package_run ORDER BY suite,model,seed;

-- 25. 단일 검색. 각 target은 index.html의 # 뒤에 사용한다.
SELECT kind,target,label FROM soc_knowledge
 WHERE label LIKE '%DMA_ERR_PAGE%' OR body LIKE '%DMA_ERR_PAGE%';
