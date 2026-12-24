# GDS 파일

| 파일 | 블록 | 공정 | 크기 |
|---|---|---|---|
| `pe_row_7nm_asap7.gds` | MAC 행 (INT8 64개 / INT4 128개) | ASAP7 | 84.3 × 84.3 µm |
| `pe_row_3nm_gt3.gds` | 같음 | GT3 | 54.65 × 54.65 µm |
| `pe_row_2nm_gt2n.gds` | 같음 | GT2N | 54.65 × 54.65 µm |
| `hbf_rd_lane_7nm_asap7.gds` | HBF 읽기 레인 | ASAP7 | 79.6 × 79.6 µm |
| `hbf_rd_lane_2nm_gt2n.gds` | 같음 | GT2N | 51.8 × 51.8 µm |
| `pe_row_fp4_7nm_asap7.gds` | M4용 FP4 연산 행 (FP4 128개) | ASAP7 | 87.0 × 87.0 µm |
| `pe_row_fp4_2nm_gt2n.gds` | 같음 | GT2N | 57.5 × 57.5 µm |

- KLayout으로 연다. 7nm 층 이름은 OpenROAD-flow-scripts의 `flow/platforms/asap7/KLayout/asap7.lyp`에 있다.
- 세 공정 모두 **제조할 수 없는 연구용 예측 PDK**다. 7nm 규칙 검사(DRC)는 0건이 아니고, 3nm·2nm는 공개 규칙 파일이 없어 검사하지 못했다. 자세한 내용은 `NPU_HBF_공동설계.md` 7절에 있다.
- 표준 셀 그림은 각 PDK의 것이고 BSD-3 라이선스를 따른다(`LICENSE.*`).
