# SoC 사양 매핑 검토판 V2

기준은 [Anthropic_concept_to_gds의 c7a3497](https://github.com/happygrowth33-lgtm/Anthropic_concept_to_gds/tree/c7a349799b765724603b5a0f43693a98dc12babf)과 [OCP HBF v0.7.0](https://www.opencompute.org/documents/ocp-hbf-architecture-specification-v0-7-0-final-pdf)이다. 저장소 및 사내 시스템과 실시간 동기화하지 않는 검토 사본이다. 원천 자료에 접근할 수 있는 범위에서만 공유한다.

## 어디서 시작할까

**index.html**을 브라우저에서 연다. 첫 화면에서 ‘신규 374건’, ‘코드 대조 14건’, ‘그룹 읽기 6건’, ‘UCIe 프로파일 5건’을 선택할 수 있다. 원문은 PDF 페이지나 해당 커밋의 행으로 연결된다. 버튼을 누르면 관련 구현과 시험 기록을 볼 수 있다. 대상 화면의 ‘연결 후보’로 돌아가면 주 연결 및 보조 연결을 모두 조회한다. 예를 들어 검색란에 test_tags.py를 넣으면 6개 후보가 나온다. 개별 후보 주소는 index.html#SOC.L146.3처럼 만든다. 외부 GitHub 파일은 해당 저장소 접근 권한이 필요하다.

**SoC-mapping.xlsx**의 ‘후보 검토’에서 D열로 연결 변경을 고르고 노란 G~I열에 판단과 근거를 남긴다. 주 대상은 F열, 검증 방법은 J열, 이전 대상은 O열이다. P열은 관련 파일의 종류, Q열은 세부 코드 대조 결과다. 개인용 엑셀 변경 사항은 DB나 승인 시스템에 자동 등록되지 않는다.

## 매핑 결과

|분야|후보|신규 연결|주 대상 수정|보조 연결 추가|NPU 분해 유지|기존 제안 유지|RTL·점검·결과 모두 연결|
|---|---:|---:|---:|---:|---:|---:|---:|
|HBF|1,223|249|171|0|0|803|826|
|NPU|506|38|63|290|79|36|431|
|UCIe|335|14|26|141|0|154|322|
|공통 SoC|73|73|0|0|0|0|21|
|합계|2,137|374|260|431|79|993|1,600|

후보마다 주 대상 1개를 지정했고 보조 연결은 1,208건이다. 신규 374건 중 기존 HBF 기능 123건, NPU 설계 목표 17건, 규칙 16건, 시스템 목표 17건으로 173건을 연결했다. 나머지 201건은 전기·물성 52건, 동작과 인터페이스 34건, 검증 절차 28건, 물리 설계 23건, 아키텍처 가정 11건, 운영 53건으로 구분했다. 이 201건에는 40개 주제를 사용했다. 다른 후보의 세부 구현과 공통 계약까지 포함해 별도 주제는 56개다. 기존 대장의 변경·정정안 374건은 이번 신규 연결 374건과 ID가 다른 집합이다.

- ‘주 대상 수정’은 이전 분류를 보존한 재분류 제안이다. 예를 들어 HBF 57쪽의 ID별 순서 규정은 읽기 크기에서 읽기 순서로 옮겼다. ‘보조 연결 추가’는 기존 주 대상을 유지하고 보조 대상이나 검증 방법을 구체화한 항목이다. ‘기존 제안 유지’ 993건은 이전 추출기의 분류이며 검수 대기 상태다.
- 2,137은 원문에서 추출한 검토 단위 수다. 업무 지침 44건과 참고 문구 24건은 기능 집계에서 제외한다. 산정과 가정, 권고, 조건부 사양, 표의 행은 제품별 채택과 중복 검토를 거쳐야 한다. 남은 항목 전체를 확정 요구사항 수로 해석할 수 없다.
- 자료 연결 수는 주 대상이나 보조 대상에서 현재 경로가 있는 RTL(.sv), 점검 경로, 결과 파일을 각각 하나 이상 찾은 수다. 이들이 서로 다른 대상이나 실행에서 왔을 수도 있다. 537건에는 세 종류 중 하나 이상이 없다. 물리 인증서나 운영 지침은 RTL이 필요하지 않을 수 있다. 기존 사양 문장이나 시험의 판정은 개별 후보에 자동 승계하지 않았다. 최종 승인 정보는 없으며 trace.acceptance는 모두 NULL이다.
- HBF 원문 130쪽에서 같은 페이지에 정규화한 문구가 한 번만 나타나고 기존 문장의 기록 행과 주·보조 대상이 겹친 경우를 별도로 표시했다. §6 프로파일의 5개 하위 조건은 목록의 시작 행에 연결했다. 123개 후보와 기존 문장 147개 사이의 위치 연결 172건이다. 같은 위치라도 조건의 의미와 범위가 다를 수 있다. HBF 기존 문장 326개는 clause-trace.csv에서 별도로 찾는다. 후보 개수와 합산하지 않는다.
- NPU R1~R23의 79개 세부 조건은 원문을 분해한 검토안이다. UCIe 후보는 HBF 조항과 내부 문서·코드를 포함한다. UCIe 3.0과 AoU 0.8 전문을 독립 대조하지 않았으므로 전체 규격의 완전성이나 준수를 판정할 수 없다.

## 먼저 확인할 근거

1. HBF07.p015.b05.s01은 64 B 단위 읽기와 4 KiB 페이지 경계를 다룬다. hbf_rd_port.sv 162~169행에 정렬 및 종료 위치 검사가 있다. 기존 read_sizes_547, read_sizes_547_2, read_sizes_548에 현재 입력과 맞는 시험이 있다. 통합 시험 read_codes는 이전 입력으로 실행됐다.
2. HBF07.p078.b10.s01부터 b14.s01까지의 5개 조건에는 공통 문장 clause/ucie_3366이 연결된다. 이 문장에 직접 등록된 시험은 없다. hbf_link_core.sv 123~127, 157~161행과 hbf_link_tx.sv 118~119행은 9비트 USER와 14비트 ID를 Basic Profile의 FLEX를 이용해 전달한다. hbf_link_cfg.sv 126~132행은 상대 프로파일 값이 0이 아니면 준비를 막는다. 표준 상대방과의 Sync 메시지, SYNC 필드, Error 메시지 및 필드별 디코딩을 독립 검증해야 한다.
3. SOC.L146.1~SOC.L147.2는 그룹 읽기 번호와 진행 조건을 다룬다. mem_node.sv 145~158행의 카운터와 test_tags.py 24행의 실행 테이블 검사를 구분했다. demo_a와 demo_b에서 1·2 웨이브 및 2·3레이어의 조합 8개가 통과했고 각각 행 또는 열을 누락한 16개 오류를 검출했다. 전체 모델 크기의 테이블 생성은 두 모델의 studies/soc_arch/models 내 TOML에 [engine]이 없어 tools/soc/mktable.py 339행에서 멈췄다. 이 실행은 파이썬 테이블 검사이며 RTL의 무교착이나 스텝 경계 재사용을 입증하지 않는다. 전체 칩 RTL 시뮬레이션을 새로 수행하지 않았다.
4. SOC.L224.1의 양방향 복사는 chan_dma.sv와 test_dma.py의 동시 리셋 검토 지점으로 연결했다. 링크 단독 손실에서 미완료 쓰기의 데이터 무결성과 진행 보장은 별도 시험이 필요하다.

## 파일과 재현

- mapping.csv는 전체 후보와 주 대상 자료, 보조 ID, 세부 확인 내용을 담았다. new-374.csv와 revised.csv는 신규와 수정 행만 담았다. links.csv의 target_id와 artifacts.csv의 trace_id를 조인하면 보조 대상의 파일까지 찾을 수 있다. topics.csv에는 검토 주제별 한계, observations.csv와 exact-lines.csv에는 직접 대조한 14건과 행 위치가 있다.
- source-ledger.csv는 3,815개 전체 원문 단위, candidates.csv는 후보만 담았다. requirements.csv는 기존 HBF 50개 기능과 NPU 23개 설계 목표다. 기존 누락 파일 6개는 artifacts.csv에서 available=0으로 남겼으며 자료 보유 수에서 제외했다.
- trace.sqlite의 mapped_candidates, mapping_link, mapping_impact, candidate_files, source_anchor, anchor_evidence, topic_evidence, mapping_check 뷰 및 테이블을 queries.sql에서 조회한다. 시험 실행 시점·지문·결과는 evidence에 있다. 기존 object와 edge, 과거의 재시험 기록 및 요구사항 판정은 바꾸지 않았다.
- generated 폴더는 변경 전 V1 사본과 종전 문서다. V2의 수치와 검토 상태는 루트 파일이 기준이다. mapwork/crosswalk.jsonl은 후보 ID, 원문 지문, 이전 대상과 수정 제안을 보존한다. Python 3.12에서 아래와 같이 실행한다. 출력 위치는 새 폴더로 지정한다. 엑셀은 별도 제공한 검토 파일이며 재생성 대상에는 들어가지 않는다.

~~~sh
python3 -B mapwork/build.py generated rebuilt
python3 -B mapwork/workbook_check.py rebuilt SoC-mapping.xlsx
sqlite3 -readonly rebuilt/trace.sqlite < queries.sql
~~~

선택적으로 mapwork/integrity.py에 출력 폴더와 기준 커밋을 포함한 Git 저장소를 순서대로 전달하면 파일과 행을 점검한다. mapwork/verify_ui.py는 Playwright와 Chromium을 사용한다. 신규 주제의 기준은 topics.txt에, 상세 관찰은 focus.txt에 있다. V1과 동일한 순서에서만 쓰는 routing.txt와 decisions.py는 ID 기반 crosswalk.jsonl의 생성 근거다. 이 변환 자체를 재현하려면 sources/spec.txt가 별도로 필요하다. 원문 PDF는 포함하지 않았다. 원문과 정규화 전 텍스트의 SHA-256은 mapwork/source-hashes.txt에 보존했다.
