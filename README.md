# HBF를 쓰는 NPU: concept → GDS

모델 가중치를 High Bandwidth Flash(HBF)에서 읽는 NPU를 개념, 성능 모델, RTL, 검증, 배치배선(GDS)까지 오픈소스 도구로 설계하는 저장소다. 지금 기준은 MiniMax M4다. 전문가(MoE expert) 가중치 1.5 TB를 HBF 스택 4개에 나눠 담고, 스텝마다 정해진 순서로 전부 읽는다.

## 지금까지 나온 값

| 무엇 | 값 | 어떻게 얻었나 |
|---|---|---|
| HBF 스택 읽기, tR 2 µs | 3.07 TB/s | RTL 시뮬레이션, 채널 하나 × 16 |
| 같은 구성, tR 3 µs | 2.80 TB/s | 위와 같음 |
| 어텐션이 시간의 23.5 %를 막을 때 | 2.64 TB/s, HBM을 거치면 3.07 TB/s | 위와 같음 |
| 한 스텝 전체, 요청 128개 | 2.98 TB/s, 사용자당 32.5 tok/s, 패키지 4,162 tok/s | 성능 모델 (RTL 측정과 0.5 % 안에서 일치) |
| 85 °C를 지키며 계속 읽을 때 | 0.94 TB/s | 공개된 발열 모델과 8 pJ/bit에서 계산 |

채널당 플레인 128개와 tR 2~3 µs는 SK hynix America 논문의 가정이다. 실제 제품 값은 공개되지 않았다. M4 가중치도 아직 공개되지 않아 크기와 모양이 같은 임의 값으로 돌린다. 목표에 못 미친 항목(발열, 읽기 교란 수명, 패키지 크기 등)은 `ontology/`에 그대로 적혀 있다.

## 폴더

| 폴더 | 내용 |
|---|---|
| `ontology/` | 출처 → 결정 → 요구사항 → 구성품 → 검증 → 지표를 잇는 객체와 연결. `index.html`을 브라우저로 열면 그림으로 보인다 |
| `rtl/` | HBF 읽기 레인, 가중치 대기 회로(HBM 링), FP4·INT 연산 행과 타일 (SystemVerilog) |
| `tb/` | HBF 채널 모델, HBM 모델, cocotb 시험 |
| `model/` | M4 패키지 성능 모델(`m4_model.py`), 구성 탐색(`explore.py`) |
| `flow/` | OpenROAD 배치배선, 사인오프, DRC, GDS 그림 |
| `gds/` | 배치배선 결과 (7 nm, 3 nm, 2 nm). KLayout에서 `.gds.gz`를 바로 연다 |
| `results/` | 시험과 배치배선 결과 값, 그림 |
| `NPU_HBF_공동설계.md`, `HBF_SG3_구현계획.md` | 첫 버전의 설계 문서. DeepSeek-V3와 채널당 뱅크 64개를 가정했다. M4 기준으로 고쳐 쓰는 중이다 |

## 돌려 보기

```bash
pip install verilator==5.54.0 cocotb==2.1.0 numpy
NAME=skh_2us TR=2000 SENSE=0,0 python tb/run.py bandwidth BANK_LG=5        # 채널 대역폭
ATT=0.235 RING=0.5 LAYERS=4 EXPERTS=8 python tb/run.py m4 ROWS=2 HA_W=17   # HBM을 거칠 때와 아닐 때
python model/m4_model.py --check && python model/explore.py                # 모델과 RTL 대조, 구성 탐색
python ontology/build.py && python ontology/page.py                        # 지표를 다시 채우고 페이지를 만든다
```

배치배선은 Docker의 `openroad/orfs` 이미지로 돌린다(`flow/run_orfs.sh`). 스펙 원문은 [OCP](https://www.opencompute.org/)에서 받는다(저장소에는 넣지 않았다).

세 공정(ASAP7, GT3, GT2N) 모두 **제조할 수 없는 연구용 예측 PDK**다. `gds/`의 표준 셀 그림은 각 PDK의 것이며 BSD-3 라이선스를 따른다(`gds/LICENSE.*`).
