# SoC 개발 현황과 펌웨어 지식 베이스 V6

## V10.1 · Physical design and PPA

Open the [English package dashboard](physical.html) locally or follow **Physical design & PPA** from an IP in [SDD](index.html#sdd/need/ecc). The [physical inventory](physical.sqlite) is a companion to [trace.sqlite](trace.sqlite). Both databases use the same 53 reviewed block names, run IDs, catalog cell counts and 139 IP-to-RTL layout links. The companion adds block hierarchy, copies, per-stage reports, timing, area, memory, power, source comparisons and ECO builds. The [review pin](mapwork/sdd/physical.json) identifies both Git commits and the distributed file hashes.

The package projection includes two NPU compute dies at 686,868,742 reported standard cells each and four HBF base dies at 28,031,056 each. The sum of **1,485,861,708** excludes uncounted work, memory array internals, analog PHY and fillers. These ASAP7 block results span different implementation stages. Package routing, production LVS and full signoff remain open.

Use [the accounting guide](https://github.com/happygrowth33-lgtm/soc_knowledge_space/blob/d5ea2fa6a8aad86d781c8868975d361a0e3c85c2/physical/README.md) for the 13 gaps and memory definitions. The [SQL examples](https://github.com/happygrowth33-lgtm/soc_knowledge_space/blob/d5ea2fa6a8aad86d781c8868975d361a0e3c85c2/db/physical_queries.sql) work in both databases that hold the physical inventory. From this directory, open `trace.sqlite` and run the following queries.

```sql
ATTACH DATABASE 'physical.sqlite' AS pd;
SELECT die, copies, die_cells, package_cells, leaf_macros, missing_areas, gaps
FROM pd.ppa_die_totals ORDER BY die;
SELECT DISTINCT l.criterion_id, l.source_path, l.relation, p.block, p.stage,
       p.cells, p.report, p.freshness
FROM sdd_layout_link l JOIN pd.ppa_block_status p USING (block)
WHERE l.criterion_id='need/ecc' ORDER BY p.block, l.source_path;
SELECT die, block, parent_only_ips FROM pd.ppa_mapping_coverage WHERE linked_ips=0;
```

Only `ppa_inventory` and its aggregate views account for physical quantities. Shared requirement links overlap. A parent path or an area scenario is context for review and carries no approval credit.

```sh
python3 -B mapwork/sdd/physical.py ../../../soc_knowledge_space --check
python3 -B mapwork/sdd/refresh.py ../../../soc_knowledge_space --check
```

The second command includes the first check during V8.1 reconciliation. A reviewed physical release stays pinned even when requirement activity continues. For a new baseline, use `--sync FULL_KNOWLEDGE_COMMIT` in place of `--check` on the first command, then verify the new artifacts, refresh the distribution checksums and commit the companion, HTML and pin together. Changes to the schema or baseline totals require a review in [the exporter](mapwork/sdd/physical.py).

## Micro Architecture Planning

Open [the English SDD view](index.html#sdd/MA-READ-ECC) locally. **Micro Architecture Planning** lists 52 drafts and 13 proposals. Pick a plan to compare the IPs it covers. Expand any stage to see the requirement, design decisions, source lines, verification evidence and PnR scope. Search for `MA-DMA` or `MA-ATTN` and export the filtered rows with their plan revisions. The SDD totals still count 200 reviewed IPs once each. 62 proposals are available for planning and stay outside that baseline.

The [Knowledge Space catalog](https://github.com/happygrowth33-lgtm/soc_knowledge_space/tree/main/planning) owns the plan definitions. [The projection](mapwork/sdd/planning.json) pins their Git revision and digest. `refresh.py` retrieves committed JSON, validates the shared design, compares source and test links and refreshes the English dashboard on reconciliation. A plan change never approves an IP. The rendering scripts are reviewed locally and checked against the pinned crosswalk by `knowledge.py`.

Run the commands below from `ontology/mapping`. [planning.py](mapwork/sdd/planning.py) opens `trace.sqlite` read-only. Its `attach(db, snapshot)` function installs session-local tables `micro_architecture` and `ma_allocation` plus views `ma_trace`, `ma_rtl`, `ma_evidence` and `ma_physical`. Filter by both `plan` and `ip_id` for individual results. Physical links in the design database identify a direct or enclosing block. The browser also displays the wiki's wider IP-level physical scope.

```sh
python3 -B mapwork/sdd/planning.py MA-READ-ECC
python3 -B mapwork/sdd/planning.py sys/S31
python3 -B mapwork/sdd/refresh.py ../../../soc_knowledge_space --check
```

## V8.1 · Sync Status

Open **SDD (EN)** and expand **Sync Status** for source commits, version history, mapping, pending changes and DB differences. New requirements enter through one JSON file per ID under the repository root’s `sync/requirements/`. The reviewed trace database stays intact. See the [intake format and webhook setup](https://github.com/happygrowth33-lgtm/soc_knowledge_space/blob/main/wiki/V8.1.md). Local pushes trigger a refresh. The peer notification uses `SDD_SYNC_TOKEN` when configured. Scheduled reconciliation runs independently.

기준은 [Anthropic_concept_to_gds의 c7a3497](https://github.com/happygrowth33-lgtm/Anthropic_concept_to_gds/tree/c7a349799b765724603b5a0f43693a98dc12babf)과 [OCP HBF v0.7.0](https://www.opencompute.org/documents/ocp-hbf-architecture-specification-v0-7-0-final-pdf)이다. 저장소 및 사내 시스템과 실시간 동기화하지 않는 검토 사본이다. 원천 자료에 접근할 수 있는 범위에서만 공유한다.

## English SDD dashboard

Open [SDD requirements](index.html#sdd/sys/S31) in a local copy of the dashboard or select **SDD (EN)**. Choose **Retest required** to inspect changed inputs and test results. Use **Export CSV** to download the current list in English. The [display glossary](mapwork/sdd/english.json) translates reviewed source phrases. IDs, results, links and approval status come from the original records. Other workbench tabs and the original CSV files remain in Korean.

## V8 · 재검증 대상과 새 시험 근거

[변경 목록](https://github.com/happygrowth33-lgtm/soc_knowledge_space/blob/main/wiki/V8.md) · [판정 규칙과 JSON 및 JUnit 형식](https://github.com/happygrowth33-lgtm/soc_knowledge_space/blob/main/wiki/V8-guide.md) · [현재 판정 데이터](mapwork/sdd/v8.json)

SDD 탭에서 **Retest required**를 선택한다. 요구사항별로 소스·벤치 변경, 실험 형상 차이, 새 결과 파일과 남은 시험을 확인할 수 있다. 예를 들어 `nand/N30`에는 페이지 이동 시험을, `nand/N29`에는 디렉터리 전송 시험을 연결한다. 배포된 수용 판정, 기존 실행 근거와 제품 승인은 별도다. 위키의 추가 제안은 전체 200개 설계 IP의 통계와 구분한다.

각 저장소는 main 푸시 시 자체 화면을 재계산하고, 30분 간격의 GitHub Actions 일정으로 상대 저장소의 변경을 확인한다. 실행 시점은 GitHub 대기열에 따라 늦어질 수 있다. 실행 결과를 Git의 `verification/sdd/`에 등록하면 두 저장소의 실제 시험 입력 커밋을 대조한다. 대시보드는 코드나 회로 시험을 실행하지 않는다.

두 저장소를 나란히 받은 경우 이 디렉터리에서 다음 명령으로 같은 처리를 재현한다. 스캐너는 Knowledge Space의 검토 커밋과 SHA-256을 확인한 뒤 사용한다. 입력 데이터는 양쪽 현재 Git 트리에서 읽는다.

```sh
python3 -B mapwork/sdd/refresh.py ../../../soc_knowledge_space
python3 -B mapwork/sdd/refresh.py ../../../soc_knowledge_space --check
sha256sum -c --quiet SHA256SUMS
```

## SoC Knowledge Space와 연결된 SDD

[통합 현황](https://github.com/happygrowth33-lgtm/soc_knowledge_space/blob/a452deb45874980e2ab075f72d50d03c34ac5393/wiki/SDD.md) · [IP 매핑 CSV](https://github.com/happygrowth33-lgtm/soc_knowledge_space/blob/a452deb45874980e2ab075f72d50d03c34ac5393/wiki/sdd.csv) · [통합 DB](https://github.com/happygrowth33-lgtm/soc_knowledge_space/blob/a452deb45874980e2ab075f72d50d03c34ac5393/db/soc.sqlite) · [판정 기준](https://github.com/happygrowth33-lgtm/soc_knowledge_space/blob/a452deb45874980e2ab075f72d50d03c34ac5393/wiki/SDD-workflow.md)

대시보드의 **SDD** 탭에서 `sys/S31`을 선택한다. **SoC Knowledge Space** 상자에서 [위키 배정과 근거](https://github.com/happygrowth33-lgtm/soc_knowledge_space/blob/a452deb45874980e2ab075f72d50d03c34ac5393/wiki/sdd/SYS.md#ip-sys-s31) 및 [검증 기록](https://github.com/happygrowth33-lgtm/soc_knowledge_space/blob/a452deb45874980e2ab075f72d50d03c34ac5393/wiki/trace/V-sys-S31.md)을 연다. 설계의 `SS-FAULT`와 공유 경로 `SS-HOST`를 위키의 `SS-QUAL`에서 검토할 수 있다. `W15`에서 부분 페이지 노출과 중복 완료 여부를 확인한다. 이 조건은 `gap`이며 제품 승인은 연결되지 않았다.

연결 키는 검토한 IP ID다. 두 저장소의 상위 분류는 별도로 유지한다. 설계의 주관 200건과 공유 배정 59건을 IP 200개에 연결했다. 위키 제안 62건은 설계 진행률에 포함하지 않는다. [HBF 상태 차이](https://github.com/happygrowth33-lgtm/soc_knowledge_space/blob/a452deb45874980e2ab075f72d50d03c34ac5393/wiki/SDD.md#hbf-review-differences)는 실험 환경과 설계 그래프가 달라 재검토할 대상이다.

두 저장소를 원래 이름으로 같은 폴더 아래에 받으면 [연결 모드](index.html?paired=1#sdd/sys/S31)로 두 대시보드를 오갈 수 있다. 독립 배포본은 GitHub의 고정된 위키 문서로 연결된다. 아래 명령을 이 디렉터리에서 실행하면 두 저장소의 고정 버전, 공통 IP, 배정, 검증 판정과 링크 대상을 확인한다.

```sh
python3 -B mapwork/sdd/knowledge.py ../../../soc_knowledge_space
(cd ../../../soc_knowledge_space && python3 tools/sdd.py check ../Anthropic_concept_to_gds)
```

위키에서 새 검토본을 채택한 뒤 첫 명령에 `--sync "$WIKI_COMMIT"`을 붙여 전체 커밋 ID를 지정한다. [고정된 연결 정보](mapwork/sdd/knowledge.json)를 검토한 뒤 아래 재생성 절차를 따른다. 설계 DB 해시나 IP 판정이 다르면 연결을 갱신하지 않는다.

## 하나의 DB로 현황과 FW 동작 찾기

[대시보드](index.html)를 저장해 브라우저에서 연다. [SQLite](trace.sqlite)는 같은 데이터의 조회용 사본이다. 화면은 장치에 접근하지 않는다. 원본 링크를 열 때만 네트워크와 저장소 권한이 필요하다.

|사용자|시작점|확인할 내용|
|---|---|---|
|SoC 설계·검증|**SoC 현황**|분야별 분모와 구현·검증, 차단된 8건의 원인과 다음 작업, 패키지 시험, 물리 설계 단계|
|펌웨어 개발|**FW 지식 베이스**|기동, 호스트 명령, 링크 초기화, DMA, Read, Write, Erase, 모델 실행, 열·리프레시 관리, 장애 복구의 10개 절차와 33개 점검 단계|
|드라이버·디버깅|**레지스터·ABI**|주소 공간과 비트 배치, 읽기·쓰기 부작용, 실제 코드, 로그 값 해석, 연결된 IP 상태|
|아키텍처·IP 담당|**SDD (EN)** 또는 **전체 검색**|요구사항의 주관·공유 경로, 담당 제안과 검증 근거. FW 관련 항목은 해당 가이드와 주소로 돌아갈 수 있다.|

### 두 가지 조회 예시

1. `DMA_DONE` 또는 `0x3000002C`를 검색한다. **예시 입력**을 누르면 RTL 시험에서 얻은 `0x80038104`가 유효 1, 채널 3, 태그 129(0x81), 오류 4로 나뉜다. 실기 디버거에서 이 주소를 읽으면 완료 한 건을 소비한다. 비파괴 조회에는 `DMA_STATE`를 사용한다. IRQ 처리는 완료 값을 저장하고 `DMA_ERR_PAGE`의 bit31을 확인한 뒤 `DMA_ERR_CODE`로 오류 한 건을 꺼낸다. `sys/S31` 링크에서 전송 도중 링크가 끊길 때의 검증 범위를 확인한다.
2. `CMD_FLASH_UP`에서 리셋 순서와 타임아웃을 확인한다. `VOLT_OK`는 AON 오프셋 0x240, `BUCC`는 채널 MMIO 오프셋 0x00C다. 채널 주소에서 `LINK_START[30]`은 1, AON에서는 0이다. `LINK_STATUS`에서 CPU별 로컬 채널 번호를 바꿔 주소를 계산한다. `need/power_up`에서 기존 기동 시험의 차단 사유를 확인한다.

호스트는 이전 `box.done`을 보관하고 `box.arg`를 먼저 쓴 뒤 `box.cmd`를 쓴다. `cmd`가 0이 되면 접수한 것이다. `done` 증가 후 `result`를 확인한다. `CMD_RESET`은 일반 완료 절차를 거치지 않는다. HBF Read의 0x7은 소거된 페이지이고 Write의 0x7은 프로그램 실패다. HBF 상태, DMA 오류와 `E_*`를 분리해 해석한다.

### 데이터 범위와 해석

* [개발 현황](soc-progress.csv)은 하드웨어 기준 199개 중 구현 경로 확인 83개(41.7%), 검증 충족 49개(24.6%)다. 모델 전용 1개를 제외하고 미채택 7개를 포함한다. 일부 구현 53개에는 완료 점수를 주지 않았다. 검증 충족 49개, 공백 135개, 차단 8개, 미채택 7개가 합계 199개다. 승인과 조직별 업무 배정은 미연동이다.
* [FW 업무와 요구사항](fw-trace.csv)은 IP 31개에 대해 39개 주관 경로를 연결한다. 주소나 테스트와 IP를 연결한 것은 탐색 용도다. 개별 레지스터의 적합성 증명이나 제품 승인은 별도 절차다. 기동 시각, 온도 등 실측값은 없다.
* [FW 인터페이스 JSON](fw-interface.json), [주소·ABI](fw-registers.csv), [필드](fw-fields.csv), [명령·상태·결과](fw-api.csv), [HBF 응답 예시](fw-responses.csv), [절차](fw-steps.csv)를 제공한다. CPU 측 70개, HBF AON 24개와 채널 57개는 반복 인스턴스를 한 번씩 센 151개 정의다. 메일박스·장애 로그·실행 테이블 항목 58개는 별도다. 필드 275개 중 HBF 채널 124개는 생성 원본에서 왔다. 나머지는 RTL과 코드에서 정리한 주요 필드다. 제품 전체 IP의 레지스터나 모든 예약 비트를 망라하지 않는다.
* `fw_register.address`는 CPU와 box에서는 절대 바이트 주소, HBF·AON·table·fault에서는 바이트 오프셋이다. 반복 주소는 첫 위치와 `stride`를 사용한다. `NULL`인 리셋 값은 미지정 또는 동적 값이다. 사양 행 번호는 변환 텍스트 기준이며 PDF 쪽 번호가 확인된 경우에만 페이지로 이동한다. `fw_constant`에는 RV32용 컴파일러로 구한 크기, 오프셋, 매크로 및 열거 상수가 들어 있다.
* [신규 FW 시험](fw-tests.csv)은 기기와 CPU를 모델링한 가상 보드 35/35(시드 1), 실제 `dma_regs` 블록의 Verilator 벤치 6/6이다. 독립 소거 명령은 메일박스에 없다. Erase 가이드에 직접 연결한 FW 단독 시험은 0건이다. 자동 소거 및 Secure Erase의 기존 조건은 SDD에서 확인한다.
* [저장된 패키지 결과](soc-package.csv)는 CPU0 PLAY와 CPU1 RAW를 사용한 통합 실험 4건 및 이전 분산 실험 4건이다. 동일 소스에서 다시 빌드한 `ctl.bin`과 `rom.hex`의 SHA-256이 두 결과 파일에 기록된 값과 일치했다. V6에서는 패키지 전체 시뮬레이션을 다시 돌리지 않았다. 실험은 축소 구성과 메모리 모델을 사용했고 통합 실험의 `real`은 연산 다이 사이 브리지에 한정된다. 전체 크기 모델, 물리 칩 및 열·성능 검증은 남아 있다.
* [조회 예제 20~25](queries.sql)에서 `soc_knowledge`로 통합 검색하고 `fw_register_status`와 `fw_trace`로 구현·검증·후속 업무를 확인한다. `soc_knowledge.target`은 대시보드 주소의 `#` 뒤에 쓴다. 예를 들어 `index.html#fw/flash`, `index.html#reg/DMA_DONE`, `index.html#sdd/sys/S31`이다.

### FW 근거를 갱신할 때

일반 DB 빌드는 저장된 입력만 사용한다. 기준 커밋이 바뀌면 `mapwork/ac/capture.py`의 `BASE`와 SDD 입력을 함께 검토한다. `mapwork/kb/*.psv`의 소스 행과 설명, 레지스터 접근 속성, IP 및 시험 관계는 사람이 검토한 항목이다. 새 형상의 RTL과 헤더에 맞춰 재검토한다. `verify_kb.py`는 고정한 설계와 저장소 HEAD의 관련 트리가 달라지면 알린다.

아래 명령은 고정된 소스를 임시 디렉터리에 풀어 펌웨어와 HBF CSR 정의를 재생성하고 두 시험을 실행한다. 이때 `mapwork/kb`의 JSON 입력이 갱신된다. Python 3.12, Git, tar, RISC-V 지원 Clang 및 LLVM 19, GCC와 C++20, Verilator 5.054를 사용했다. 가상 보드 시험에는 저장소의 `tb/soc/ctl/fw_virt.py` 실행 환경이 필요하다. `--dma`는 DMA 블록만 재시험한다.

~~~sh
python3 -B mapwork/kb/capture.py --replay
~~~


## SDD로 설계와 검증을 따라가기

[대시보드](index.html)를 내려받아 **SDD (EN)**을 선택한다. [200개 항목의 주관 경로](sdd-review.csv)와 [동작별 44개 확인 지점](sdd-operations.csv)은 한국어 CSV로도 제공한다. SDD 판정에는 기존의 시험 기록을 사용했다. 제품 RTL과 기존 합격 판정은 유지했다.

### Knowledge Space의 네 계층

|관리 계층|개수|관리 대상|예시|
|---|---:|---|---|
|Product / Architecture · ARD|7|사용자 요청, 제품 목표와 설계 결정에서 정리한 아키텍처 목표 초안|ARD-DATA · 모델 데이터 무결성|
|SoC Spec (Requirement)|22|시스템이 지켜야 할 동작과 제약. 사양 문장은 같은 객체의 근거로 연결|SOC-ERASE · 자동 소거와 보안 소거의 범위 구분|
|Subsystem Requirement|49|하위 시스템에 할당할 동작과 인터페이스 책임|SS-ER-AUTO · 페이지 0 프로그램 전 소거 완료|
|IP Requirement|200|구현·검증을 담당할 IP 또는 공동 검증 대상에 할당한 기존 합격 기준|need/write_order · 블록 내 페이지 쓰기 순서|

요구사항 ID가 같은 항목의 판정은 한 번만 저장한다. 200개 항목은 서로 다른 IP 블록 수를 의미하지 않는다. 공동 검증, 공급사 인증과 모델 평가도 포함한다. 업무를 나누기 위한 주관 할당 200건과 공통 참조 59건을 [전체 경로](sdd-path.csv)에 담았다. 상위 항목별 [현황](sdd-summary.csv)은 연결된 고유 IP 요구사항으로 계산하고 모델을 별도 집계한다. 서로 다른 상위 항목의 분모는 합산할 수 없다.

**개발 입력**에서 OCP HBF v0.7.0, 저장소에 기록된 사용자 요청, FW 및 공정 근거를 확인할 수 있다. 호스트 AXI 포트가 설계 경계이므로 [PCIe는 제외](../../docs/design/soc.md#L374)했다. 정식 고객 문서와 승인된 ARD는 확인되지 않았다. 제품 목표 7개와 SoC 문구 22개는 이 범위를 검토하기 위해 도출한 초안이다. 22개는 제품 전체 사양의 완전성이나 사양 원문의 문장 수를 나타내지 않는다.

### 읽기·쓰기·소거 예시

1. **Read → R11**에서 페이지 이동과 전압 재시도 중 발생할 수 있는 데이터 오류를 확인한다. `nand/N30`은 `finding/own.2`로 차단돼 있다. 필요한 재시험 이름과 RTL 위치를 함께 볼 수 있다.
2. **Write → W06**과 **Erase → E01**은 서로 다른 할당 경로에서 `clause/write_order_2274`를 참조한다. 페이지 0 자동 소거는 통과했지만 W05의 거절 후 오류 정보는 근거가 약해 `need/write_order` 전체는 미충족이다.
3. **Erase → E06**의 프로그램·소거 시간은 매체 모델의 관측값이다. 실물의 tERS와 tPROG는 공급사 조건과 비교해야 한다. **Secure Erase → A01**은 관리 명령의 CT와 비트맵 범위를 다루며, A02는 지원하지 않는 암호 소거의 거절을 확인한다.
4. 읽기 13개, 쓰기 15개, 블록 소거 10개, 보안 소거 6개는 기존 조건에서 고른 확인 지점이다. 예외 분기와 공유 조건이 포함된다. 전체 패키지가 연속 실행한 명령 로그나 44개의 독립된 시험으로 해석하지 않는다.

### Data · Logic · Traceability와 업무 실행

|단계|화면·데이터|운영 기준|
|---|---|---|
|Planning|`sdd_work`, 후속 업무 필터|주관·공유 경로를 따라 담당과 업무를 제안한다. 외부 티켓은 생성하지 않는다.|
|RTL / FW|`acceptance_source`, `sdd_step`|설계 커밋의 파일·행·해시를 보존한다. 파일 옆 **영향 조회**에서 직접 연결된 항목을 찾는다.|
|Verification|[조건별 실행 근거](sdd-checks.csv), `sdd_issue`|세부 조건과 IP 판정을 나눠 보고, 시험이 없는 조건과 열린 결함을 보존한다. 시험 링크 658건에는 재사용 기록이 포함된다.|
|PnR|[관련 블록](sdd-pnr.csv), [물리 현황](../../docs/layout_state.md)|100개 항목에 관련 블록 18개의 기록을 연결했다. 직접 일치와 상위 블록을 구분한다. ASAP7 블록 단계는 해당 다이의 제조 승인과 별개다.|
|승인|각 계층의 `approval`|외부 승인과 연동하기 전까지 NULL을 유지한다. 도구에서 임의로 승인하지 않는다.|

[변경 영향](sdd-impact.csv)은 연결된 원문·코드·시험·결함·레이아웃 기준의 검토 대상이다. 전이적인 모든 RTL 의존성을 분석하지 않는다. [조회 예시](queries.sql) 16~20번으로 상위 목표와 후속 작업을 역추적할 수 있다. 대시보드 주소 끝에 `#sdd/E01`, `#sdd/SOC-READ`, `#sdd/nand/N30`을 붙이면 해당 화면을 연다.

[입력](mapwork/sdd/inputs.psv), [ARD](mapwork/sdd/architecture.psv), [SoC](mapwork/sdd/soc.psv), [하위 시스템과 할당](mapwork/sdd/subsystem.psv), [동작별 조건](mapwork/sdd/operations.psv)을 검토한 뒤 아래 명령으로 다시 생성한다. 핀·코드 위치나 기준 커밋을 변경하면 `python3 -B mapwork/sdd/capture.py`로 기준 리비전을 다시 캡처하고 영향을 받는 기존 시험의 유효성도 재검토한다.

## 합격 기준과 판정

[대시보드](index.html)를 내려받아 브라우저에서 연다. **충족 현황**에서 분야 카드를 선택하고 행을 펼치면 요구사항별 합격 기준, 구현 위치, 검증 조건, 실행 근거와 남은 사유를 볼 수 있다. 검색창에서 `need/collect`, `npu/R8`, `ucie/995`를 각각 찾아보거나 파일명과 시험명으로 검색한다. `index.html#ac/ucie/995` 형식의 주소로도 열 수 있다. CSV 버튼은 현재 조회한 항목만 저장한다.

|평가 범위|구현 경로 확인|검증 충족|
|---|---:|---:|
|HBF 전체 50개 기능|30/50 · 60.0%|8/50 · 16.0%|
|HBF 미채택 옵션 7개 제외|30/43 · 69.8%|8/43 · 18.6%|
|NPU 하드웨어 22개|11/22 · 50.0%|0/22 · 0.0%|
|UCIe 프로젝트 링크 조건 17개|9/17 · 52.9%|8/17 · 47.1%|
|NAND 제어기·매체 44개|25/44 · 56.8%|25/44 · 56.8%|
|TSV 수직 연결·복구 28개|3/28 · 10.7%|3/28 · 10.7%|
|시스템·양산 38개|5/38 · 13.2%|5/38 · 13.2%|

[전체 평가 항목 200개](requirement-register.csv)에는 기존 90개와 [신규 검토표 110개](qualification-review.csv)가 있다. 상위 기능과 하위 조건이 겹치므로 분야별 분자를 더해 칩 전체 진척률을 계산하지 않는다. NPU의 모델 전용 항목 한 개는 하드웨어 분모에서 제외했다.

**구현률**은 평가 대상 중 필수 데이터·제어 경로를 RTL 또는 펌웨어에서 확인한 비율이다. 항목마다 같은 가중치를 주며 336개 코드·자료 위치와 검토 사유를 남겼다. 일부 구현, 미구현, 미확인, 미채택과 모델 전용 항목은 하드웨어 구현 분자에서 제외한다. 경로가 확인돼도 기능 오류나 성능 미달이 있을 수 있다. 합성 면적, 개발 공수, 배치·배선 진행률과는 별도 지표다.

**검증 충족률**은 같은 분모에서 구현을 확인하고 등록된 필수 조건을 전부 증명한 항목의 비율이다. 열린 결함이나 실행 차단이 우선하며 시험 누락, 입력 변경, 약한 근거, 축소 시험만으로는 통과할 수 없다. `gap`에는 근거 부족도 포함되므로 실패율로 해석하지 않는다. 이 기준은 엔지니어링 검토안이다. 사내 최종 승인과 연동되지 않아 `trace.acceptance`와 `acceptance_criterion.approval`은 모두 NULL이다.

* HBF는 저장소의 50개 기능과 326개 문장을 기준으로 한다. 기존 입력 일치 173개, 쓰기 재실행으로 추가된 42개, 링크 점검으로 추가된 8개, NAND 명령 벤치에서 재확인한 2개를 합쳐 **225개 문장**에 근거가 있다. 미지원 BIST 명령의 거절 동작처럼 세부 문장이 통과해도 제품 기능을 보류한 경우는 기능 충족에서 제외했다. `own.1` 기동 오류와 `own.2` 페이지 이동 오류의 영향은 5개 기능에 남아 있다.
* NPU는 [설계서 §2](../../docs/design/soc.md)의 R1~R23과 79개 세부 조건을 추적한다. R8은 체인 모델 전용이다. 6개 지점이 모두 하한을 충족해 R8을 포함한 검증은 **1/23 · 4.3%**다. 4채널·32행 벤치의 채널당 링크 측정값 192 GB/s와 기본 체인 설정을 사용했다. M4는 전문가 24개, V4.1-Flash는 96개이며 대체 블록이 들어 있다. 전체 시스템의 RTL 처리량과 열 제한은 평가하지 않는다. R1은 동일한 형상에서 메시 전후의 유효 대역폭을 비교해야 한다. R3의 전체 모델 실행 테이블 생성은 여전히 차단돼 있다.
* UCIe는 HBF 링크 조항 13개 중 `clause/ucie_3366`을 필드·메시지별 5개로 나눈 17개 항목이다. HBF와 겹치므로 분야별 수치를 합산하지 않는다. UCIe 3.0 및 AoU 0.8 전체 규격의 준수율은 산정하지 않았다. 기본 프로파일에서의 FLEX 시험은 HBF Profile 상호운용성의 근거로 쓰지 않았다. 링크 기동 단독 시험도 베이스 다이 기동 결함을 해소하지 않는다.
* 원문 후보 2,137건 중 2,031건은 하나 이상의 기준과 연관된다. 나머지 106건은 매핑 탭의 **합격 기준 미연결**에서 본다. 검토 주제·업무 지침 등도 포함돼 있어 독립적인 제품 요구사항인지 먼저 판단해야 한다. 관계를 따라 상위 결과를 후보에 복사하지 않는다.

### NAND, TSV 및 시스템·양산

대시보드에서 **신규 110개**를 선택하면 HBF 사양에서 도출한 조건 28개, 내부 설계 기준 52개, 추가 제안 30개를 볼 수 있다. 원문 인용은 출처를 나타낸다. 합격 기준과 검증 방법은 프로젝트 검토안이며, 추가 제안은 사양 준수 의무로 계산하지 않는다. 담당 조직과 우선순위도 제안이다. P0는 안전·데이터 무결성 또는 설계 확정에 앞서 검토할 항목, P1은 후속 검토 항목으로 분류했다.

* **NAND**의 25건은 명령 분배, 부팅·메타데이터 복구, 오류 정정, 불량 관리 등 지정한 디지털 조건이 충족됐다. 매체 모델만 통과하면 검증 근거 부족으로 남긴다. `nand/N30`은 페이지 이동과 재시도가 겹치는 `own.2` 결함으로 차단돼 있다. 85°C 전원 인가 상태에서 24시간 보존, 읽기 교란, 마모에 따른 오류율 등은 시료·공급사 자료가 필요하다.
* **TSV**에서는 `tsv/T01`~`T03`의 디지털 전단만 확인했다. `hbf_die_chain`의 각 경로에서 양방향 1,152비트와 명령 정체, 경로별 리셋을 시험했다. 단선·단락 검출, 실제 예비선 전환 및 접합 신뢰성은 미검증이다. `tsv/T16`은 NAND에 저장한 수리표를 읽기 위해 이미 복구된 경로가 필요한 상황을 다룬다. 초기 우회 경로나 재진단을 입증해야 한다.
* `tsv/T11`의 32+1은 내부 제안이다. [참조 계산](mapwork/ac/qualification/shift.py)에서 방향별로 나눈 32개 경로는 논리 신호 81,824비트에 예비선 2,592개가 필요하다. 마지막 그룹까지 포함한 크기 3·26·32에 단일 고장 64개와 이중 고장 885쌍을 대입했다. 이 계산은 실제 배선·전원·접지·제어선의 물리 개수 또는 RTL 시험 실적에 포함하지 않는다.
* **시스템·양산**의 5건은 열 제어와 직접 접근 잠금 조건이다. 전원 시퀀스, 양산 검사, 펌웨어 관리, ESD와 조립 신뢰성, 링크 단절 중 DMA 원자성(`sys/S31`), 지연 응답·그룹 번호 재사용, 64채널 오류 전파도 추적한다. 패키지 전체 검증에는 별도 근거가 필요하다.

[카탈로그](mapwork/ac/qualification/requirements.psv)에 항목별 원문 식별자·코드 위치·시험·판정 조건이 있다. `qualification_parent`로 기존 기능과의 관계를, `qualification_reference`로 원문과 원래의 후보 분류를 확인한다. 기존 후보에서 제외한 문구도 설계의 배경으로 인용할 수 있다. `evidence_reuse`는 같은 세부 조건의 시험만 명시적으로 공유한다. `qualification_summary`는 분야·세부 분야·출처·우선순위별 분모와 분자를 제공한다.

### 근거와 재현 방법

[요구사항별 판정](acceptance-criterion.csv), [분모별 지표](acceptance-scope.csv), [세부 조건](acceptance-item.csv), [설계 근거](acceptance-source.csv), [시험 근거](acceptance-evidence.csv), [후보별 기준 연결](candidate-review.csv)은 [SQLite](trace.sqlite)의 동명 테이블·뷰와 일치한다. CSV 이름의 하이픈은 SQL에서 밑줄로 쓴다. `acceptance_summary`는 모델까지 포함한 분야별 전체 목록이고, 첫 화면의 하드웨어 수치는 `acceptance_scope`에서 `scope='hardware'`로 조회한다. `acceptance_evidence.evaluated_under`로 공통 링크 시험의 출처를 확인한다. HBF 사양·NPU 설계서 탭은 비교할 수 있도록 이전 추적 결과를 유지했다.

- [판정 기준](mapwork/ac/criteria.txt)과 [평가 코드](mapwork/ac/evaluate.py)는 설계 커밋과 시험 입력을 고정해 사용한다. 설계 변경 시 기준 커밋, 검토한 코드 위치와 해시, 기준 DB, 영향을 받는 시험과 기대 입력을 함께 갱신하고 재검토한다. `mapwork/ac/capture.py`는 Git 객체에서 원문 행과 SHA-256을 얻는다.
- HBF 쓰기 재실행은 `generated/code/checks/write.xml`의 46건과 `rerun.json`의 입력 지문을 확인했다. 별도 단일 채널 `SEED=1 python tb/hbf_top/run.py top PL_LG=4 BLK_LG=4 LB_W=3 STAGES=4` 실행은 10건 통과 뒤 중단해 집계에 사용하지 않았다.
- 어댑터 기능 45건, 실제 프로토콜 계층과의 연동 16건, 필수 기능이 빠진 상대의 협상 거부 2건을 실행했다. [시험 요약](mapwork/ac/runs/rtl-summary.log)에 사례별 결과가 있다. 판정에는 각 조건에 지정한 사례만 사용한다. 거부 시험 두 건은 상대가 광고하는 Streaming 또는 Format 6 비트를 하나씩 끄고 벤치의 기존 패리티 처리를 사용했다. 제품 RTL은 변경하지 않았다.
- [NAND·TSV 시험 기록](mapwork/ac/runs/storage-summary.log)과 [실행별 명령 및 결과](mapwork/ac/runs/storage.json)를 구분했다. RTL 대상 46건은 명령 24건(0·4·8단), 부팅 9건, 열 제어 10건, [수직 경로 시험](mapwork/ac/qualification/vertical.py) 3건이다. 매체 모델 33건에는 의도한 오사용 검출 16건이 포함된다. 초기 범위 검사에서 기본값 NBLK=128은 블록 100이 유효해 5/6건만 검출했다. 이 실행은 제외하고 저장소의 NBLK=69 설정으로 같은 시험을 실행해 6/6건을 검출했다. 모두 단일 시드와 축소 형상에서 얻은 결과다.
- 저장된 실행 자료를 사용한 DB 재생성은 아래 파일과 재현 절을 참고한다. 아래 명령은 Git 저장소 최상위에서 시험 자체를 다시 실행할 때 쓴다. 기준 커밋을 임시 폴더에 내보내므로 기존 결과 파일이 유지된다. 실행 환경은 Verilator 5.054, cocotb 2.1.0, C 컴파일러와 저장소의 Python 의존성을 사용했다.

~~~sh
for suite in func link stream format6 chain
do
  python3 -B ontology/mapping/mapwork/ac/replay.py "$suite" /tmp/ac-runs
done
python3 -B ontology/mapping/mapwork/ac/qualification/replay.py /tmp/storage-runs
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
- source-ledger.csv는 3,815개 전체 원문 단위, candidates.csv는 후보만 담았다. requirements.csv에는 기존 HBF 50개 기능과 NPU 23개 설계 목표 외에 UCIe 17개와 신규 110개가 있다. 기존 73개 행에는 과거 판정이 유지된다. 현재 판정은 requirement-register.csv에서 확인한다. 기존 누락 파일 6개는 artifacts.csv에서 available=0으로 남겼으며 자료 보유 수에서 제외했다.
- trace.sqlite의 mapped_candidates, mapping_link, mapping_impact, candidate_files, source_anchor, anchor_evidence, topic_evidence, mapping_check 뷰 및 테이블을 queries.sql에서 조회한다. 시험 실행 시점·지문·결과는 evidence에 있다. 기존 object와 edge, 과거의 재시험 기록 및 요구사항 판정은 바꾸지 않았다.
- generated 폴더는 변경 전 V1 사본과 종전 문서다. V6의 수치와 검토 상태는 루트 파일이 기준이다. mapwork/crosswalk.jsonl은 후보 ID, 원문 지문, 이전 대상과 수정 제안을 보존한다. Python 3.12에서 아래와 같이 실행한다. 출력 위치는 새 폴더로 지정한다. 엑셀은 별도 제공한 검토 파일이며 재생성 대상에는 들어가지 않는다.

~~~sh
python3 -B mapwork/build.py generated rebuilt
python3 -B mapwork/workbook_check.py rebuilt SoC-mapping.xlsx
python3 -B mapwork/verify_acceptance.py rebuilt
python3 -B mapwork/verify_sdd.py rebuilt
python3 -B mapwork/verify_ui.py rebuilt
python3 -B mapwork/verify_sdd_ui.py rebuilt
python3 -B mapwork/verify_kb.py rebuilt
sqlite3 -readonly rebuilt/trace.sqlite < queries.sql
~~~

verify_acceptance.py는 기준 커밋을 포함하는 Git 저장소에서 실행한다. 선택적으로 mapwork/integrity.py에 출력 폴더와 기준 커밋을 포함한 Git 저장소를 순서대로 전달하면 파일과 행을 점검한다. mapwork/verify_ui.py는 Playwright와 Chromium을 사용한다. 신규 주제의 기준은 topics.txt에, 상세 관찰은 focus.txt에 있다. V1과 동일한 순서에서만 쓰는 routing.txt와 decisions.py는 ID 기반 crosswalk.jsonl의 생성 근거다. 이 변환 자체를 재현하려면 sources/spec.txt가 별도로 필요하다. 원문 PDF는 포함하지 않았다. 원문과 정규화 전 텍스트의 SHA-256은 mapwork/source-hashes.txt에 보존했다.
