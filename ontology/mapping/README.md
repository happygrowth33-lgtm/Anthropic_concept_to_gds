# SoC 요구사항별 구현·검증 현황 V3

기준은 [Anthropic_concept_to_gds의 c7a3497](https://github.com/happygrowth33-lgtm/Anthropic_concept_to_gds/tree/c7a349799b765724603b5a0f43693a98dc12babf)과 [OCP HBF v0.7.0](https://www.opencompute.org/documents/ocp-hbf-architecture-specification-v0-7-0-final-pdf)이다. 저장소 및 사내 시스템과 실시간 동기화하지 않는 검토 사본이다. 원천 자료에 접근할 수 있는 범위에서만 공유한다.

## 합격 기준과 판정

[대시보드](index.html)를 내려받아 브라우저에서 연다. **충족 현황**에서 분야 카드를 선택하고 행을 펼치면 요구사항별 합격 기준, 구현 위치, 검증 조건, 실행 근거와 남은 사유를 볼 수 있다. 검색창에서 `need/collect`, `npu/R8`, `ucie/995`를 각각 찾아보거나 파일명과 시험명으로 검색한다. `index.html#ac/ucie/995` 형식의 주소로도 열 수 있다. CSV 버튼은 현재 조회한 항목만 저장한다.

|평가 범위|구현 경로 확인|검증 충족|
|---|---:|---:|
|HBF 전체 50개 기능|30/50 · 60.0%|8/50 · 16.0%|
|HBF 미채택 옵션 7개 제외|30/43 · 69.8%|8/43 · 18.6%|
|NPU 하드웨어 22개|11/22 · 50.0%|0/22 · 0.0%|
|UCIe 프로젝트 링크 조건 17개|9/17 · 52.9%|8/17 · 47.1%|

**구현률**은 평가 대상 중 필수 데이터·제어 경로를 RTL 또는 펌웨어에서 확인한 비율이다. 항목마다 같은 가중치를 주며 199개 코드·자료 위치와 검토 사유를 남겼다. 일부 구현, 미구현, 미확인, 미채택과 모델 전용 항목은 하드웨어 구현 분자에서 제외한다. 경로가 확인돼도 기능 오류나 성능 미달이 있을 수 있다. 합성 면적, 개발 공수, 배치·배선 진행률과는 별도 지표다.

**검증 충족률**은 같은 분모에서 구현을 확인하고 등록된 필수 조건을 전부 증명한 항목의 비율이다. 열린 결함이나 실행 차단이 우선하며 시험 누락, 입력 변경, 약한 근거, 축소 시험만으로는 통과할 수 없다. `gap`에는 근거 부족도 포함되므로 실패율로 해석하지 않는다. 이 기준은 엔지니어링 검토안이다. 사내 최종 승인과 연동되지 않아 `trace.acceptance`와 `acceptance_criterion.approval`은 모두 NULL이다.

* HBF는 저장소의 50개 기능과 326개 문장을 기준으로 한다. 기존 입력 일치 173개, 쓰기 재실행으로 추가된 42개, 이번 링크 점검으로 추가된 8개를 합쳐 **223개 문장**에 근거가 있다. 미지원 BIST 명령의 거절 동작처럼 세부 문장이 통과해도 제품 기능을 보류한 경우는 기능 충족에서 제외했다. `own.1` 기동 오류와 `own.2` 페이지 이동 오류의 영향은 5개 기능에 남아 있다.
* NPU는 [설계서 §2](../../docs/design/soc.md)의 R1~R23과 79개 세부 조건을 추적한다. R8은 체인 모델 전용이다. 6개 지점이 모두 하한을 충족해 R8을 포함한 검증은 **1/23 · 4.3%**다. 4채널·32행 벤치의 채널당 링크 측정값 192 GB/s와 기본 체인 설정을 사용했다. M4는 전문가 24개, V4.1-Flash는 96개이며 대체 블록이 들어 있다. 전체 시스템의 RTL 처리량과 열 제한은 평가하지 않는다. R1은 동일한 형상에서 메시 전후의 유효 대역폭을 비교해야 한다. R3의 전체 모델 실행 테이블 생성은 여전히 차단돼 있다.
* UCIe는 HBF 링크 조항 13개 중 `clause/ucie_3366`을 필드·메시지별 5개로 나눈 17개 항목이다. HBF와 겹치므로 분야별 수치를 합산하지 않는다. UCIe 3.0 및 AoU 0.8 전체 규격의 준수율은 산정하지 않았다. 기본 프로파일에서의 FLEX 시험은 HBF Profile 상호운용성의 근거로 쓰지 않았다. 링크 기동 단독 시험도 베이스 다이 기동 결함을 해소하지 않는다.
* 원문 후보 2,137건 중 2,019건은 하나 이상의 기준과 연관된다. 나머지 118건은 매핑 탭의 **합격 기준 미연결**에서 본다. 검토 주제·업무 지침 등도 포함돼 있어 독립적인 제품 요구사항인지 먼저 판단해야 한다. 관계를 따라 상위 결과를 후보에 복사하지 않는다.

### 근거와 재현 방법

[요구사항별 판정](acceptance-criterion.csv), [분모별 지표](acceptance-scope.csv), [세부 조건](acceptance-item.csv), [설계 근거](acceptance-source.csv), [시험 근거](acceptance-evidence.csv), [후보별 기준 연결](candidate-review.csv)은 [SQLite](trace.sqlite)의 동명 테이블·뷰와 일치한다. CSV 이름의 하이픈은 SQL에서 밑줄로 쓴다. `acceptance_summary`는 모델까지 포함한 분야별 전체 목록이고, 첫 화면의 하드웨어 수치는 `acceptance_scope`에서 `scope='hardware'`로 조회한다. `acceptance_evidence.evaluated_under`로 공통 링크 시험의 출처를 확인한다. HBF 사양·NPU 설계서 탭은 비교할 수 있도록 이전 추적 결과를 유지했다.

- [판정 기준](mapwork/ac/criteria.txt)과 [평가 코드](mapwork/ac/evaluate.py)는 설계 커밋과 시험 입력을 고정해 사용한다. 설계 변경 시 기준 커밋, 검토한 코드 위치와 해시, 기준 DB, 영향을 받는 시험과 기대 입력을 함께 갱신하고 재검토한다. `mapwork/ac/capture.py`는 Git 객체에서 원문 행과 SHA-256을 얻는다.
- HBF 쓰기 재실행은 `generated/code/checks/write.xml`의 46건과 `rerun.json`의 입력 지문을 확인했다. 별도 단일 채널 `SEED=1 python tb/hbf_top/run.py top PL_LG=4 BLK_LG=4 LB_W=3 STAGES=4` 실행은 10건 통과 뒤 중단해 집계에 사용하지 않았다.
- 어댑터 기능 45건, 실제 프로토콜 계층과의 연동 16건, 필수 기능이 빠진 상대의 협상 거부 2건을 실행했다. [시험 요약](mapwork/ac/runs/rtl-summary.log)에 사례별 결과가 있다. 판정에는 각 조건에 지정한 사례만 사용한다. 거부 시험 두 건은 상대가 광고하는 Streaming 또는 Format 6 비트를 하나씩 끄고 벤치의 기존 패리티 처리를 사용했다. 제품 RTL은 변경하지 않았다.
- 저장된 실행 자료를 사용한 DB 재생성은 아래 파일과 재현 절을 참고한다. 아래 명령은 Git 저장소 최상위에서 시험 자체를 다시 실행할 때 쓴다. 기준 커밋을 임시 폴더에 내보내므로 기존 결과 파일이 유지된다. 실행 환경은 Verilator 5.054, cocotb 2.1.0, C 컴파일러와 저장소의 Python 의존성을 사용했다.

~~~sh
for suite in func link stream format6 chain
do
  python3 -B ontology/mapping/mapwork/ac/replay.py "$suite" /tmp/ac-runs
done
~~~

## 기존 매핑 보기

**매핑** 탭에서 ‘신규 374건’, ‘코드 대조 14건’, ‘그룹 읽기 6건’, ‘UCIe 프로파일 5건’을 선택할 수 있다. 원문은 PDF 페이지나 해당 커밋의 행으로 연결된다. 버튼을 누르면 관련 구현과 시험 기록을 볼 수 있다. 대상 화면의 ‘연결 후보’로 돌아가면 주 연결 및 보조 연결을 모두 조회한다. 예를 들어 검색란에 test_tags.py를 넣으면 6개 후보가 나온다. 개별 후보 주소는 index.html#SOC.L146.3처럼 만든다. 외부 GitHub 파일은 해당 저장소 접근 권한이 필요하다.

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
- generated 폴더는 변경 전 V1 사본과 종전 문서다. V3의 수치와 검토 상태는 루트 파일이 기준이다. mapwork/crosswalk.jsonl은 후보 ID, 원문 지문, 이전 대상과 수정 제안을 보존한다. Python 3.12에서 아래와 같이 실행한다. 출력 위치는 새 폴더로 지정한다. 엑셀은 별도 제공한 검토 파일이며 재생성 대상에는 들어가지 않는다.

~~~sh
python3 -B mapwork/build.py generated rebuilt
python3 -B mapwork/workbook_check.py rebuilt SoC-mapping.xlsx
python3 -B mapwork/verify_acceptance.py rebuilt
sqlite3 -readonly rebuilt/trace.sqlite < queries.sql
~~~

verify_acceptance.py는 기준 커밋을 포함하는 Git 저장소에서 실행한다. 선택적으로 mapwork/integrity.py에 출력 폴더와 기준 커밋을 포함한 Git 저장소를 순서대로 전달하면 파일과 행을 점검한다. mapwork/verify_ui.py는 Playwright와 Chromium을 사용한다. 신규 주제의 기준은 topics.txt에, 상세 관찰은 focus.txt에 있다. V1과 동일한 순서에서만 쓰는 routing.txt와 decisions.py는 ID 기반 crosswalk.jsonl의 생성 근거다. 이 변환 자체를 재현하려면 sources/spec.txt가 별도로 필요하다. 원문 PDF는 포함하지 않았다. 원문과 정규화 전 텍스트의 SHA-256은 mapwork/source-hashes.txt에 보존했다.
