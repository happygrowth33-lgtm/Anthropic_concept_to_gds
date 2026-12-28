# HBF, NPU, UCIe 사양 추적 사본

index.html을 내려받아 브라우저로 열면 별도의 서버 없이 검색할 수 있다. 사양서와 소스 파일은 외부 링크다. 예를 들어 후보 검토 대장의 HBF §6 필터에서 5개 항목을 본 뒤 need/ucie를 눌러 설계 파일과 기존 시험을 확인한다. 전체 검색에서 ucie_adapter.sv, test_link_start, chan_dma.sv 또는 results/soc_integrated.json을 검색하면 연결된 항목으로 돌아갈 수 있다. URL 뒤에 #npu%2FR3, #need%2Fecc, #INV, #UC, #OPS를 붙여 직접 열 수 있다.

## 파일

- 검토보고서.md는 근거의 범위, 제외 항목, 검증 제안과 운영 책임을 설명한다.
- trace.sqlite는 SQLite 3용 조회 사본이다. queries.sql에는 읽기 전용 조회 예시가 있다.
- candidates.csv는 검토 후보 2,137건이다. source-ledger.csv에는 제외와 보류를 포함한 추출 단위가 있다. 각 행을 승인된 독립 요구사항으로 간주하면 안 된다.
- requirements.csv의 HBF 50개는 기존 기능 묶음이다. NPU 23개는 설계서의 식별자다. 기능별 상태와 시험 자료의 종류는 서로 다른 지표다.
- clause-trace.csv는 HBF 326문장을 시험명, 결과 파일, 명령, 서명과 연결한다. 행 단위는 시험 결과 연결이므로 문장을 셀 때 고유 문장 ID로 집계한다. 전체 버전은 SQLite object.data에 있다.
- figures-and-tables.csv는 OCP 원문의 그림·표 색인이다. review-actions.csv는 검토 요청 제안이다. 어떤 것도 원격 시스템에서 실행하지 않는다.
- code/checks에는 실제 로컬 재실행 XML과 결과 요약, 비교 실험, 참조 모델 검사 결과가 있다. 발행된 원본 결과와 별도 보관한다. 파일의 ID와 내부 경로는 정해진 커밋을 기준으로 해석한다.

## 데이터와 재현 방법

기준 커밋은 c7a349799b765724603b5a0f43693a98dc12babf다. git에 기록된 그래프의 상태와 현재 입력으로 메모리에서 재생성한 상태를 비교한다. 기능·문장·규칙·목표와 링크의 출처는 원 저장소다. NPU 구현 후보와 분야 간 관련 링크는 검토안이다. candidate_impact는 상위 항목을 통한 경로만 보여준다. 기능 승인이나 직접 증명으로 승계하지 않는다. 과거 clauses.json에 기록된 절 번호는 원본대로 보존했다. 일부 절 번호가 부정확하므로 원문 행과 PDF 쪽을 우선한다. 예를 들어 ucie_3366은 본문 78쪽의 §6이다.

기본 조회에는 Python이 필요 없다. 아래는 압축 해제한 루트에서 실행한다. 검증 스크립트는 Python 표준 라이브러리를 사용한다.

```sh
python3 -B code/verify.py .
sqlite3 -readonly trace.sqlite < queries.sql
```

다시 만들 때는 저장소 코드를 로드하므로 신뢰하는 깨끗한 체크아웃만 사용한다. 출력 폴더는 소스 저장소 밖의 새 폴더로 정한다. 원본 PDF는 포함하지 않았다. 검토보고서의 OCP 링크에서 구한 사본을 사용한다. 여기서는 Python 3.12, PyMuPDF 1.26.6과 Poppler pdftotext를 썼다.

```sh
python3 -B code/trace.py /path/to/repo --pdf /path/to/hbf.pdf --out ./rebuilt
python3 -B code/verify.py ./rebuilt
```

현 커밋에 고정된 결과다. 재생성은 보관된 검증 기록을 사용한다. 다른 리비전에 적용할 때에는 후보 연결과 실행 기록을 검토하고, 해당 버전의 형상 및 기준값과 화면의 비교 수치를 같이 바꿔야 한다. 다른 버전의 실행을 최신 근거로 잘못 인식하지 않도록 기본 실행은 버전을 확인한다.

아래 명령은 별도 복사본에서 수행한 시험이다. 마지막 명령은 results/hbf_wr_tests.json을 갱신한다. 실행 전후에 ontology/build.py --check와 동일한 계산을 메모리에서 수행해 code/checks/rerun.json의 변화량을 확인했다. 기존 기록 변경을 원하지 않는 곳에서 마지막 명령을 실행하지 않는다.

```sh
SEEDS=1-2 WAVES=1,2 STEPS=2 LAYERS=3 REUSE=0,1 python tb/soc/ref/test_ref.py demo_a demo_b
SEEDS=1-2 WAVES=1,2 STEPS=2 LAYERS=3 REUSE=0,1 python tb/soc/ref/test_order.py demo_a demo_b
python tb/soc/die/test_package_io.py -v
SEED=1 python tb/hbf_wr/run.py write
```

## 조회 원칙

1. 원천 객체와 방향 관계는 object와 edge에서 찾는다. requirement 타입 21개는 시스템 수준의 목표다. HBF의 need와 NPU의 R번호를 조회하는 뷰는 requirements다.
2. hbf_clause, hbf_test, hbf_issue에서 근거를 추적한다. matches_inputs는 벤치별 서명 계산 규칙에 따른 유효성이다. 임의 변경 방지나 모든 시험 조건의 완전성을 증명하지 않는다. 원문과 설계의 모순은 담당자가 판정한다.
3. scenario는 패키지 실행 묶음이다. metadata에 커밋과 펌웨어·형상 설명이 있다. local_change는 이번 HBF 재실행 이후 달라진 항목만 담았다. 현재 커밋 판정과 합치지 않는다.
4. 파일 목록과 링크를 검토할 때 artifact.available과 related.provenance를 확인한다. trace.acceptance는 승인 시스템이 없어 NULL이다. 유효한 승인 기록이 없을 때 수치 0으로 해석하지 않는다.
5. 외부 시스템의 ACL을 재현하지 않으므로 데이터 파일은 원 자료 접근 권한이 있는 범위에서만 취급한다.
