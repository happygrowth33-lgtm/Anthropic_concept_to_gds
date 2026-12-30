# R3와 NPU 채널의 접점 대조

두 채널 시험 설계의 u_flash 위치에 npu_flash_end R3를 맞춰 대조했다. 채널 원점에서 위로 6,598.848 µm 떨어져 있고 회전이나 반전은 없다. GDS의 한 격자는 0.25 nm다.

| 항목 | 채널 단독 시험 | 스트립 포함 시험 |
| --- | ---: | ---: |
| 신호 핀의 이름·층·사각형 일치 | 6,593 | 6,593 |
| M8 전원선 일치 | 623 | 623 |
| VDD의 V8 접점 | 33,588 | 33,588 |
| VSS의 V8 접점 | 33,696 | 33,696 |
| 비아 배열에서 계산한 V8 컷 수 | 5,717,580 | 5,717,580 |
| 접점 누락·추가·금속 밖 이탈 | 0 | 0 |

두 열은 같은 위치를 서로 다른 채널 설계에서 확인한 결과다. 각 전원선에는 같은 전원의 M9 스트랩이 108개씩 연결된다. V8 접점 67,284곳에는 VSS용 좁은 비아 312곳이 포함된다.

북쪽에서 폭을 480 nm에서 406 nm로 바꾼 내부 VDD 선에는 상위 채널 V8이 직접 닿지 않는다. 아래쪽 V7 접점 83곳의 컷 332개는 모두 M8 선 안에 있다. 가장 가까운 VSS 선까지 1,012 nm, 블록 위쪽 경계까지 16 nm가 남는다. 금속 폭 감소에 따른 전압 강하와 전류 밀도는 별도 해석이 필요하다.

## 검사 범위와 재현

채널 GDS 두 개는 기존 핀 표현을 유지한다. 채널에 R3 내부를 병합한 전체 DRC, 상위 타이밍, 전압 강하 검증은 아직 완료되지 않았다. 전원선의 1 nm 이동, 금속 기록 하나의 누락, 전원 이름 오류를 메모리상 복사본에 주입해 각각 검출했다.

- measured/rails.csv는 전원선의 R3 좌표, 채널 높이와 V8 접점 수를 담았다. 좌표 단위는 nm다.
- measured/geometry.json의 원시 좌표 단위는 0.25 nm다. measured/interface.json은 최종 대조 결과다.
- 압축 해제 후 SHA256SUMS를 확인한다. 원본 GDS 대조에는 Python 3.11 이상, KLayout Python 0.30.14와 별도 NPU-FLASH-END-R3-Connected.zip 안의 R3 GDS가 필요하다. FLASH_GDS에 해당 파일 경로를 지정한다.

    python3 -B tools/verify.py measured
    mkdir replay
    python3 -B tools/landings.py layouts/parent.gds layouts/with-strip.gds layouts/npu_flash_end.lef replay
    python3 -B tools/metal.py "$FLASH_GDS" replay
    python3 -B tools/signals.py "$FLASH_GDS" layouts/npu_flash_end.lef replay
    python3 -B tools/verify.py replay
    cmp measured/interface.json replay/interface.json
