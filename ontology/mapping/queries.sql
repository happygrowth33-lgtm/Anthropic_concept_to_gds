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
