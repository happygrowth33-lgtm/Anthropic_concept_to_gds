# HBF를 쓰는 NPU: concept → GDS

가중치를 High Bandwidth Flash(HBF)에서 읽는 NPU를 개념, 성능 모델, RTL, 검증, 배치배선(GDS)까지 오픈소스 도구로 설계하는 저장소다.

| 폴더 | 내용 |
|---|---|
| `NPU_HBF_공동설계.md` | 전체 설계와 결과 (roofline, 구조, 검증, GDS) |
| `HBF_SG3_구현계획.md` | OCP HBF v0.7.0 스펙에서 뽑은 최고 속도(SG3, 3.07 TB/s) 구현 계획 |
| `rtl/` | HBF 읽기 레인, MAC 행과 타일 (SystemVerilog) |
| `tb/` | HBF 채널 모델과 cocotb 시험 |
| `model/`, `hbf_bw_model.py` | 대역폭·성능 모델, roofline 그림 |
| `flow/` | OpenROAD 배치배선, 사인오프, DRC, GDS 그림 |
| `gds/` | 배치배선 결과 (7 nm, 3 nm, 2 nm). KLayout에서 `.gds.gz`를 바로 연다 |
| `results/` | 시험과 배치배선 결과 값, 그림 |

돌리는 법은 `NPU_HBF_공동설계.md` 11절에 있다. 스펙 원문은 [OCP](https://www.opencompute.org/)에서 받는다(저장소에는 넣지 않았다).

세 공정(ASAP7, GT3, GT2N) 모두 **제조할 수 없는 연구용 예측 PDK**다. `gds/`의 표준 셀 그림은 각 PDK의 것이며 BSD-3 라이선스를 따른다(`gds/LICENSE.*`).
