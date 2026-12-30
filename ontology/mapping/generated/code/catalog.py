"""Korean navigation labels and proposed links. Never grant a verification or sign-off."""
HBF = dict(x.split(' ',1) for x in """channels 독립 클록으로 동작하는 16개 채널
rate 스택당 3.072 TB/s 읽기 대역폭
grades 속도 등급과 채널별 AXI 포트
read_sizes 64 B 단위의 페이지 내 읽기
write_sizes 64 B 조각을 모아 4 KiB 쓰기
types AxUSER의 명령 종류 구분
ucie AXI 전송과 UCIe CRC·재시도
phy 64레인 UCIe PHY
scratchpad 베이스 다이의 스크래치패드
batch 같은 페이지의 읽기 묶음
read_order 동일 ID의 읽기 응답 순서
read_status 읽기 상태 코드와 오류 보고
retry 읽기 전압을 바꿔 재시도
raw 쓰기 후 읽기의 일관성
collect 쓰기 조각 수집과 시간 제한
pending 보류할 수 있는 쓰기 수
write_order 블록 내 페이지 쓰기 순서
program_fail 프로그램 실패 후 복구
write_answer 플래시 저장 후 쓰기 응답
ecc 오류 정정과 비트 손실률
nand_cmd NAND 명령과 스케줄링
read_count 블록별 읽기 횟수와 경고
bad_blocks 불량 블록 교체와 퇴역
reduced 퇴역 블록 지도 유지
wear 마모 평준화
zones 영역 교환과 소거 횟수
refresh 보존을 위한 데이터 재기록
nand_init 전원 인가 후 NAND 초기화
tsv 불량 수직 연결 검출과 예비선 전환
admin_feature 기능 설정과 조회
admin_erase 보안 소거
admin_log 상태와 오류 로그
admin_bist 내장 자가 시험
admin_ucie UCIe 오류 카운터
admin_reg 메인밴드 레지스터 접근
geometry 다이·플레인·페이지 구성 정보
mmio 채널 제어와 상태 레지스터
always_on 상시 전원 레지스터
sideband UCIe 사이드밴드 레지스터 접근
irq 호스트 인터럽트
resets 외부 리셋과 데이터 보존
soft_reset 레지스터를 통한 리셋
power_up 전원 인가와 READY 진입
stop 정상 종료와 테이블 보존
heat 온도 단계별 제어
cattrip 과열 경보와 상태 유지
test_ports IEEE 1500과 직접 접근 시험 포트
firmware 펌웨어 다운로드
security 암호화와 기동 시 소거
outline 베이스 다이 크기와 모듈 배치""".splitlines())
# The summary is explanatory. Actual file links come from built_in in the graph.
HOW = dict(x.split(' ',1) for x in """hbf_base_die 각 채널의 클록과 리셋을 분리하고 채널·링크 인스턴스를 묶습니다.
hbf_rd_core 읽기 요청을 플레인에 배분하고 페이지 데이터와 상태를 돌려줍니다.
hbf_rd_port 같은 ID의 순서를 관리하고 페이지 버퍼에서 응답 비트를 보냅니다.
hbf_rd_sense 같은 페이지의 요청을 묶고 필요하면 센스 레벨을 바꿉니다.
hbf_wr_core 쓰기 조각을 페이지로 모아 프로그램 순서와 완료 응답을 관리합니다.
hbf_route 주소와 요청 종류를 보고 읽기·쓰기·관리 경로를 선택합니다.
hbf_link_dev AXI 요청과 응답을 링크 전송 단위로 변환합니다.
ucie_adapter 디지털 어댑터가 플릿의 CRC와 재전송을 처리합니다. 물리 계층은 별도 범위입니다.
hbf_blk 블록 매핑, 읽기 횟수와 퇴역 상태를 관리합니다.
hbf_therm 온도 단계에 따라 동작 제한과 경보를 제어합니다.
hbf_csr 채널 설정과 상태를 레지스터로 노출하고 관리 명령을 처리합니다.
hbf_cmd 플래시 다이에 전달할 명령을 선택합니다.
hbf_boot 기동과 종료 순서 및 관리 테이블 복구를 담당합니다.
hbf_log 상태와 오류를 로그에 기록합니다.
hbf_aon 주 전원이 꺼져 있는 동안에도 기동 신호와 상태를 관리합니다.
hbf_sbreg 사이드밴드 요청을 레지스터 트랜잭션으로 바꿉니다.
hbf_rst 리셋 입력을 걸러 각 블록에 순서대로 전달합니다.
bch_enc 쓰기 데이터에서 BCH 패리티를 생성합니다.
bch_dec 읽기 데이터의 비트 오류를 찾아 보정합니다.
hbf_ecc_dec 정정 결과를 채널의 읽기 경로와 연결합니다.""".splitlines())
# R1–R23 are taken verbatim at build time. Interpretation and related files below
# are review candidates, not links asserted by the original specification.
# id | ko | impl | paths | verification | evidence | scope | next | cross-reference
NPU = """1|전문가 가중치 공급 대역폭|메시에서 받은 활성값과 선택 정보를 어댑터가 전문가 엔진으로 넘깁니다.|rtl/engine/expert_engine.sv rtl/soc/eng_adapter.sv rtl/weight_stage.sv|tb/engine/test_speed.py tb/soc/eng/test_eng.py|results/engine_speed.json|baseline|저장된 대역폭은 메시 추가 전의 기준입니다. 같은 형상에서 메시 유무를 짝지어 비교해야 합니다.|rule/tile_rows stack_bw
2|HBM에 둔 가중치 링|스테이징 버퍼를 링 링크와 HBM 포트에 연결하고 네트워크와 포트 사용을 조정합니다.|rtl/weight_stage.sv rtl/soc/ring_link.sv rtl/soc/mem_end.sv rtl/hbm/hbm_ctrl.sv|tb/soc/eng/tb_ring_link.sv tb/hbm/test_eff.py|results/hbm_efficiency.json|baseline|단독 컨트롤러 수치로는 모든 링의 동시 양방향 대역폭과 쓰기 후 읽기를 판정할 수 없습니다.|rule/parts_of_the_ring rule/bytes_of_the_ring gap
3|한 회로와 펌웨어로 여러 모델 실행|두 Ibex CPU가 같은 펌웨어를 부팅합니다. 제어 테이블의 PLAY와 RAW 명령으로 두 다이에 작업을 분배합니다.|rtl/soc/ctl_core.sv rtl/soc/ctl_tile.sv sw/ctl/play.c tools/soc/mktable.py tools/soc/models/demo_a.toml tools/soc/models/demo_b.toml|tb/soc/distributed/test_distributed.py tb/soc/ref/test_ref.py|results/soc_integrated.json|mini|두 축소 모델은 공통 펌웨어로 실행했습니다. R4~R6의 전체 허용 범위에서 같은 바이너리와 RTL 파라미터를 확인해야 합니다.|npu/R4 npu/R5 npu/R6 pkg/integrated exact
4|전문가 형상·선택 수·활성값 폭|전문가 엔진에 선택 목록과 활성값을 넣고 FP4 연산 경로로 가중치를 보냅니다.|rtl/engine/expert_engine.sv rtl/soc/eng_adapter.sv rtl/m4_slice.sv tools/soc/check_table.py|tb/engine/test_engine.py tb/soc/ref/test_engine_in.py|results/soc_integrated.json|mini|축소 테이블 두 종류만 확인했습니다. 8비트 경로, 최대 형상 및 한계 초과 거부를 따로 검증해야 합니다.|rule/m4_inputs rule/experts_of_a_layer pkg/integrated
5|어텐션의 키·값·헤드·블록 형상|타일이 KV 버퍼에서 블록을 읽어 어텐션을 계산합니다. 통합 시험에는 8행 타일을 사용했습니다.|rtl/attn/attn_tile.sv rtl/attn/attn_kvbuf.sv rtl/attn/attn_head.sv|tb/attn/test_attn.py tb/soc/distributed/test_compute.py|results/attn_accuracy.json results/soc_integrated.json|mini|축소 모델 B도 기존 키 256·값 192 형상을 사용합니다. 전체 범위와 두 소스를 합친 softmax를 추가 확인해야 합니다.|rule/attention_rows rule/attention_multipliers fp8_rate pkg/integrated
6|인덱스 검색과 상위 블록 선택|점수 계산과 상위 블록 선택 모듈을 후보로 연결했습니다. 데모에서는 일부 목록을 외부에서 준비합니다.|rtl/vec/block_topk.sv rtl/vec/vec_score16.sv rtl/soc/vec_tile.sv|tb/vec/test_topk.py|results/vec_topk.json results/vec_topk_full.json|block|헤드 수·목록 수·집계 방식 전체를 실제 키 스캔과 연결해 확인해야 합니다.|npu/R5
7|길이가 다른 요청의 동시 실행|테이블 생성기와 참조 모델이 요청을 구성합니다. 길이가 다른 요청의 배치 효과는 별도 모델로 계산합니다.|tools/soc/mktable.py tools/soc/soc_ref.py studies/soc_arch/mixed.py||studies/soc_arch/mixed.txt|model|혼합 길이의 모델 결과입니다. 같은 테이블을 유지한 RTL 실행과 시간 비교가 필요합니다.|npu/R8
8|모델과 문맥 길이별 플래시 활용률|체인 모델에서 레이어 작업을 순서대로 실행하고 플래시가 사용 중인 비율을 계산합니다.|studies/soc_arch/play.py studies/soc_arch/runs_final.py studies/soc_arch/final.py||studies/soc_arch/final.txt|model|설계서 §19와 동일한 문맥·형상·입력 속도를 고정해 각 하한을 판단해야 합니다. 별도 시스템 목표인 95%와 기준이 다릅니다.|step_util other_model
9|메모리 평면의 동시 처리량|메시 라우터가 HBM 포트와 타일 사이의 블록을 전달합니다.|rtl/soc/mesh_node.sv rtl/soc/mesh_router.sv rtl/soc/mem_node.sv|studies/soc_arch/port_wait.py|studies/soc_arch/port_wait.txt|model|포트 모델과 전체 RTL은 검증 범위가 다릅니다. 32개 타일과 링 부하별 처리량을 확인해야 합니다.|npu/R10
10|블록 반환 지연의 99백분위수|메모리 노드가 요청을 모으고 반환 블록을 버퍼에 담습니다.|rtl/soc/mem_node.sv rtl/soc/mem_port.sv rtl/soc/mem_end.sv|studies/soc_arch/port_wait.py|studies/soc_arch/port_wait.txt|model|어텐션·행렬·링 경합별 4 KiB 블록의 99백분위 지연 분포가 필요합니다.|npu/R9
11|포트의 읽기·쓰기 동시 처리량|메모리 포트가 네트워크와 링에서 온 요청을 중재합니다.|rtl/soc/mem_end.sv rtl/soc/mem_port.sv rtl/soc/mem_node.sv|tb/hbm/test_eff.py|results/hbm_efficiency.json|baseline|컨트롤러 단독 기준입니다. 30단 레지스터와 단순 메모리 조건에서 200 GB/s 읽기 중 60 GB/s 쓰기를 측정해야 합니다.|npu/R2
12|다이 간 양방향 브리지|브리지가 메모리 평면과 패킷 평면을 계산 다이 사이의 두 링크에 분리해 싣습니다.|rtl/soc/bridge.sv rtl/soc/bridge_memory.sv rtl/soc/bridge_small.sv|tb/soc/distributed/test_peer.sh tb/soc/distributed/test_distributed.py|results/soc_integrated.json|mini|패킷 전달과 손상 트래픽 재전송을 확인했습니다. 양방향 230·180 GB/s 동시 달성은 별도 측정 대상입니다.|pkg/integrated npu/R13 rule/compute_dies
13|두 번째 평면의 활성값과 합계 전송|패킷 라우터와 엔진 어댑터가 명령·활성값·부분합을 주고받습니다.|rtl/soc/mesh_router.sv rtl/soc/eng_adapter.sv rtl/soc/eng_adapter_sum.sv|tb/soc/distributed/test_mesh_startup.py studies/soc_arch/sums.py|results/soc_integrated.json studies/soc_arch/sums.txt|mini|컨트롤러 반환 경로와 모델 계산이 있습니다. 모든 스택에서 두 다이로 동시에 전송할 때의 속도가 필요합니다.|pkg/integrated npu/R12
14|전문가 엔진의 제어 대기 방지|펌웨어에서 레이어 레코드를 발행하고 엔진 어댑터가 소비합니다.|sw/ctl/play.c rtl/soc/eng_adapter_rec.sv rtl/engine/expert_engine.sv|tb/soc/eng/test_eng.py tb/soc/ctl/test_packet.py||gap|8.5 µs 선행 발행과 지연 도착 시의 대기 동작을 계수한 결과를 연결해야 합니다.|npu/R15 npu/R16
15|어텐션 타일의 제어 대기 방지|제어 레코드를 타일 실행과 연결합니다. 축소 시험의 디스패치는 하네스가 일부 담당합니다.|sw/ctl/play.c rtl/attn/attn_tile.sv tb/soc/distributed/compute_slice.sv|tb/soc/distributed/test_compute.py||gap|600사이클 선행 발행과 늦은 레코드에 대한 타일의 유휴 사이클 측정이 필요합니다.|npu/R14 npu/R16
16|제어 CPU의 발행 시간과 점유율|Ibex 제어 타일이 펌웨어를 실행하고 메시를 통해 레코드를 발행합니다.|rtl/soc/ctl_tile.sv rtl/soc/ctl_core.sv sw/ctl/play.c|tb/soc/ctl/test_boot.py tb/soc/distributed/test_mesh_startup.py tb/soc/distributed/test_distributed.py|results/soc_integrated.json|mini|두 CPU의 명령·응답을 확인했습니다. 2 ns 기준 레코드당 150사이클 이하와 CPU 점유율 50% 이하를 측정해야 합니다.|pkg/integrated npu/R3
17|타일 간 클록 위상 여유|인접 타일은 전달 클록 포트를 쓰고 긴 경로나 비동기 경계에는 그레이 포인터를 사용합니다.|rtl/soc/ss_port.sv rtl/soc/gray_port.sv|studies/soc_arch/clock5.py|studies/soc_arch/clock5.txt|model|위상 예산 계산입니다. 경계 안에서 무오류, 경계 밖에서 시험이 오류를 잡는지 검증해야 합니다.|npu/R18
18|합성 후 블록·컨트롤러 주파수|블록별 합성 및 배치 결과를 조사할 수 있습니다. 전체 대상 목록과 코너를 맞춰야 합니다.|rtl/soc/ctl_core.sv rtl/attn/attn_tile.sv docs/design/common.md||results/attn_synth.json results/layout.json|block|일부 블록 자료입니다. TT 무배선 합성 1.15 GHz와 제어 CPU 500 MHz 기준으로 전수 대조해야 합니다.|to_layout slow_corner
19|플래시 페이지 유실 기록과 스텝 재실행|읽기 레인에서 상태를 전달하고 펌웨어가 실패 스텝을 재실행합니다. 링크 단절은 이와 관련된 별도 장애입니다.|rtl/hbf_rd_lane.sv rtl/hbf_rd_lane_ctl.sv rtl/soc/chan_dma.sv sw/ctl/play.c:109 sw/ctl/play.c:278|tb/two_die/test_two.py tb/soc/ctl/test_firmware.py|results/two_die_tests.json|block|링크 단절 시험만으로 페이지 유실 시의 스택·채널·레인·페이지 로그와 재실행 후 비트 일치를 보장할 수 없습니다.|rule/lanes_end_after_a_lost_link need/read_status need/ecc
20|다이 면적과 배선 사용률|블록별 배치와 면적 모델에서 다이 예산을 계산합니다.|studies/soc_arch/geo5.py docs/design/soc.md||studies/soc_arch/geo5.txt results/ppa.json|model|추정과 개별 블록 자료입니다. 완성 다이에서 추가 셀·RAM과 채널별 배선 사용량을 검증해야 합니다.|fits rule/die_area
21|백그라운드 플래시 관리|펌웨어가 재기록 요청을 관리하고 채널 DMA가 데이터를 이동합니다.|sw/ctl/care.c sw/ctl/dma.c rtl/soc/chan_dma.sv rtl/soc/chan_dma_rd.sv rtl/soc/chan_dma_wr.sv|tb/soc/ctl/test_care.py tb/soc/dma/test_dma.py||gap|모델·열 조건별 재기록 대역폭과 R1 대비 성능 저하 1% 이내를 동시에 측정해야 합니다.|npu/R1 need/refresh wear
22|호스트 명령 크기와 로짓 보존|호스트 명령 처리와 메일박스를 연결했습니다. 로짓의 물리적 경로는 별도로 확인해야 합니다.|sw/ctl/box.h sw/ctl/main.c rtl/soc/ctl_tile.sv|tb/soc/ctl/test_frame.py||gap|64 B 명령 형식과 로짓이 칩 밖으로 나가지 않는다는 속성을 각각 증명해야 합니다.|npu/R21
23|쓰기 완료 뒤 읽기와 반복 결정성|레코드와 카운터를 사용해 공유 주소의 연산 순서를 지정합니다. 완료 신호와 메모리 순서를 함께 확인해야 합니다.|rtl/soc/soc_rec_pkg.sv rtl/soc/mem_node.sv sw/ctl/play.c tools/soc/soc_ref.py|tb/soc/ref/test_order.py tb/soc/ref/test_ref.py tb/soc/die/test_package_io.py|results/soc_integrated.json|mini|참조 모델의 순서와 축소 실행을 확인했습니다. ADD 이후의 가시성과 위상·정지·지연을 독립 변경한 RTL 비트 비교가 남습니다.|pkg/integrated exact need/raw"""
