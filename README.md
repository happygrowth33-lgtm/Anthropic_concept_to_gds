# HBF를 쓰는 NPU: concept → GDS

모델 가중치를 High Bandwidth Flash(HBF)에서 읽는 NPU를 개념, 성능 모델, RTL, 검증, 배치배선(GDS)까지 오픈소스 도구로 설계하는 저장소다. 기준 모델은 MiniMax M4이고, DeepSeek-V4.1-Flash를 같은 회로와 패키지로 함께 계산한다. 전문가(MoE expert) 가중치를 HBF 스택 4개에 나눠 담고, 스텝마다 정해진 순서로 전부 읽는다.

## 지금까지 나온 값

| 무엇 | MiniMax M4 | DeepSeek-V4.1-Flash | 어떻게 얻었나 |
|---|---|---|---|
| 스텝마다 읽는 전문가 가중치 | 1.53 TB | 0.29 TB | 공개된 모양에서 계산, 페이지 여백 포함 |
| HBF 스택 읽기, tR 2 µs | 3.07 TB/s | 3.07 TB/s | RTL 시뮬레이션, 채널 하나 × 16 |
| 어텐션이 시간의 일부를 막을 때 | 23.5 %: 2.64 TB/s, HBM을 거치면 3.07 TB/s | 18 %: 2.73 TB/s, HBM을 거치면 3.07 TB/s | 위와 같음 |
| 전문가 절반을 HBM에 고정해 둘 때 | – | 스택마다 4.04 TB/s (HBF 2.02 + HBM 2.02) | 위와 같음, 레이어마다 전문가 12개 |
| 한 스텝 전체, 요청 128개, 문맥 294K | 2.96 TB/s, 사용자당 32.2 tok/s, 패키지 4,127 tok/s | 2.81 TB/s, 사용자당 136.1 tok/s, 패키지 17,425 tok/s | 성능 모델 (RTL 측정과 1.5 % 안에서 일치) |

tR 3 µs에서는 스택 읽기가 2.80 TB/s로 내려간다(RTL). 공개된 발열 모델과 8 pJ/bit로 계산하면 85 °C를 지키며 계속 읽을 수 있는 속도는 0.94 TB/s다.

- 채널당 플레인 128개와 tR 2~3 µs는 SK hynix America 논문의 가정이다. 실제 제품 값은 공개되지 않았다.
- 두 모델 모두 크기와 모양이 같은 임의 값으로 돌린다. M4의 가중치는 공개되지 않았고, V4.1-Flash의 가중치는 내려받지 않았다.
- 한 전문가에 토큰이 32개보다 많이 몰리면 HBM에 남긴 가중치로 나눠 계산한다. 여덟 중 하나에 네 묶음이 몰려도 스택 읽기는 3.07 TB/s 그대로였다(RTL, M4).
- FP4 타일은 전문가의 입력도 FP4로 받는다. DeepSeek의 엔진은 입력을 FP8로 두고, vLLM의 Ascend 구현은 FP4로 둔다. V4.1-Flash에서 두 방식의 정확도 차이는 공개된 값을 찾지 못했다.
- 전문가 가중치를 읽어 계산하는 길은 한 모델에 묶여 있지 않다. 같은 회로에 설정값만 바꿔 공개 모델 9개(gpt-oss-120b, DeepSeek-V4-Flash·V4.1-Flash·V4-Pro, Qwen3.5-397B, GLM-5.3, Kimi-K2.7-Code, Kimi-K3, MiniMax M4)의 전문가를 실제 크기로 넣었다. 어텐션이 시간의 23.5 %를 막을 때 HBM 없이 2.63~2.65 TB/s, HBM을 거치면 모두 3.07 TB/s이고 계산 결과는 전부 정확히 맞았다(RTL, 임의 값, `results/open_models.json`). 이 시험은 전문가 가중치의 경로만 다루고 어텐션과 라우팅은 들어 있지 않다.
  - 전문가는 플래시에 빈틈없이 이어서 놓아야 한다. 전문가마다 같은 플레인에서 시작하게 놓으면 Kimi-K3는 2.98 TB/s로 떨어진다.
  - gpt-oss-120b의 전문가(2,880 × 2,880)는 512와 256의 배수가 아니라서 0으로 채웠다. 읽는 양의 12 %가 빈 값이다.
- 목표에 못 미친 항목(발열, 읽기 교란 수명, 패키지 크기 등)은 `ontology/`에 그대로 적혀 있다.

## 폴더

| 폴더 | 내용 |
|---|---|
| `ontology/` | 출처 → 결정 → 요구사항 → 구성품 → 검증 → 지표를 잇는 객체와 연결. `index.html`을 브라우저로 열면 그림으로 보인다 |
| `rtl/` | HBF 읽기 레인, 가중치 대기 회로(HBM 링), FP4·INT 연산 행과 타일 (SystemVerilog) |
| `tb/` | HBF 채널 모델, HBM 모델, cocotb 시험 |
| `model/` | 두 모델의 패키지 성능 모델(`package_model.py`), 구성 탐색(`explore.py`), 다른 공개 모델의 크기와 상한(`open_models.py`) |
| `flow/` | OpenROAD 배치배선, 사인오프, DRC, GDS 그림 |
| `gds/` | 배치배선 결과 (7 nm, 3 nm, 2 nm). KLayout에서 `.gds.gz`를 바로 연다 |
| `results/` | 시험과 배치배선 결과 값, 그림 |
| `NPU_HBF_공동설계.md`, `HBF_SG3_구현계획.md` | 첫 버전의 설계 문서. DeepSeek-V3와 채널당 뱅크 64개를 가정했다. M4 기준으로 고쳐 쓰는 중이다 |

## 돌려 보기

```bash
pip install verilator==5.54.0 cocotb==2.1.0 numpy
NAME=skh_2us TR=2000 SENSE=0,0 python tb/run.py bandwidth BANK_LG=5        # 채널 대역폭
ATT=0.235 RING=0.5 LAYERS=4 EXPERTS=8 python tb/run.py m4 ROWS=2 HA_W=17   # M4 전문가, HBM을 거칠 때와 아닐 때
MODEL=v41f ATT=0.18 RING=0.5 LAYERS=4 EXPERTS=26 python tb/run.py m4 ROWS=2 HA_W=17    # DeepSeek-V4.1-Flash 전문가
PACK=48 MODEL=v4pro ATT=0,0.235 RING=0.5 LAYERS=4 EXPERTS=12 python tb/run.py m4 ROWS=2 HA_W=17 MEM_LG=21    # 다른 공개 모델
MODEL=v41f HRATE=231 RING=0.3 ATT=0.5 RES=4 LAYERS=8 EXPERTS=12 python tb/run.py m4 ROWS=2 HA_W=17    # 전문가 1/3을 HBM에 고정
python tb/mutate.py                                                        # 오류를 하나씩 심어 시험이 잡는지 본다
python model/package_model.py --check && python model/explore.py           # 모델과 RTL 대조, 구성 탐색
python ontology/build.py && python ontology/page.py                        # 지표를 다시 채우고 페이지를 만든다
```

배치배선은 Docker의 `openroad/orfs` 이미지로 돌린다(`flow/run_orfs.sh`). 스펙 원문은 [OCP](https://www.opencompute.org/)에서 받는다(저장소에는 넣지 않았다).

세 공정(ASAP7, GT3, GT2N) 모두 **제조할 수 없는 연구용 예측 PDK**다. `gds/`의 표준 셀 그림은 각 PDK의 것이며 BSD-3 라이선스를 따른다(`gds/LICENSE.*`).
