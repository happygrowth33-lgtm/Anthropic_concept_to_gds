"""Build a review manifest once from the frozen V1 database and PDF text.
Frozen crosswalk.jsonl uses source IDs and text hashes, never row numbers."""
from match import *
import hashlib
assert hashlib.sha256((base/'generated/trace.sqlite').read_bytes()).hexdigest()==(base/'generated/SHA256SUMS').read_text().split('trace.sqlite')[0].split()[-1].lstrip('*')
old={x['id']:dict(x)for x in con.execute("select * from trace")}
new={line.split('|')[0]:line.split('|')[1]for line in (base/'mapwork/topics.txt').read_text().splitlines() if not line.startswith('#')}
m={}
def routeone(r,ids,k,owner,action,why):
 keys=list(dict.fromkeys(ids.split()))
 assert all(x in old or x in new for x in keys),keys
 m[r['id']]={'targets':keys,'scope':k,'owner':owner,'method':action,'origin':why}
for r in data:
 x=r['proposed_parent']
 if not x:continue
 d=old[x]['domain']
 owner={'HBF':'HBF 기능 검토','NPU':'NPU 아키텍처','UCIe':'링크 설계·검증','SoC':'통합 설계'}[r['domain']]
 routeone(r,x,'derived' if r['mapping']=='source split' else 'inherited',owner,r['proposed_method'],'split' if r['mapping']=='source split' else 'prior')
t=route()
assert sorted(t)==list(range(1,375))
for i,(a,k,o,g) in t.items():routeone(blank[i-1],' '.join(a),k,o,g,'added')
def revise(r,ids,k,o,g):
 assert r['mapping']=='proposed',(r['id'],r['mapping'])
 routeone(r,ids,k,o,g,'revised' if ids.split()[0]!=r['proposed_parent'] else 'enriched')
def pdf(pattern,targets,role,method,k='functional'):
 found=[r for r in data if re.fullmatch('HBF07[.]p(?:'+pattern+')',r['id']) and r['proposed_parent']]
 assert found,pattern
 for r in found:revise(r,targets,k,role,method)
pdf('015.b06.s01','need/rate need/phy','UCIe PHY','분리된 64레인의 물리 전송률과 유효 데이터율을 각각 측정한다.','interface')
pdf('016.t01.r06','need/channels need/rate','HBF 통합','16개 호스트 채널의 개수와 독립성을 대조한다.','interface')
pdf('016.t02.r0[234]','need/geometry capacity','메모리 구성','다이·은행 수와 페이지 크기를 해당 표의 용량 계산 조건으로 확인한다.','basis')
pdf('016.t02.r05|016.b06.s03','capacity need/geometry','메모리 구성','원시 용량과 사용 가능한 용량의 산정 기준을 분리한다.','basis')
pdf('016.t03.r02','need/grades','사양 관리','등급 표의 열 제목이다. 독립 요구사항 수에서 제외한다.','context')
pdf('016.t03.r0[345]','need/grades need/rate need/phy','UCIe PHY','등급별 속도·채널 수·허용 AXI 인터페이스 수를 동일 형상으로 대조한다.','interface')
pdf('016.b03.s01','need/scratchpad need/channels','HBF 아키텍처','스크래치패드 채택 여부와 채널별 우선순위를 확인한다.')
pdf('016.b06.s0[124]','contract/interleave need/grades need/read_sizes','호스트·HBF 주소','가상 AXI 포트 간 주소 분배와 64 B 단위 제약을 확인한다.','interface')
pdf('019.b10.s01','need/nand_cmd need/read_status rule/write_status','NAND 채널','읽기·쓰기·소거별 상태가 올바른 명령에 대응하는지 확인한다.')
pdf('019.t01.r04|020.t01.r04','need/phy','UCIe PHY','메인밴드 클록 방향·차동 핀·예비선 수를 범프 맵과 대조한다.','physical')
pdf('020.t01.r09|020.t01.r11','need/phy need/sideband','UCIe PHY','사이드밴드 클록의 입출력 방향과 예비선 수를 대조한다.','physical')
pdf('020.t02.r04|084.b04.s01|084.b06.s01','physical/refclk need/power_up need/phy','클록·PHY','표의 호스트 기준 클록과 PLL 출력을 기동 시퀀스에 맞춰 구분한다.','physical')
pdf('020.t02.r05','need/power_up need/ucie','HBF 기동','READY 상승 시점과 최초 링크 명령 수락 시점을 비교한다.','interface')
pdf('042.b01.s01','need/mmio need/always_on','HBF 레지스터','CSR 접근 영역과 채널별 상태를 대조한다.','interface')
pdf('042.b01.s02','need/read_order need/write_answer','AXI 순서','같은 ID와 다른 ID의 응답 순서를 의도적으로 교차시킨다.')
pdf('042.b01.s03','need/read_order need/mmio','호스트 펌웨어','CSR 명령의 동일 ID 사용 권고를 확인한다.','interface')
pdf('042.t01.r0[2345]','need/write_sizes contract/axi','HBF 쓰기','AWID, AWLEN, WDATA, WLAST의 비트 폭과 버스트 경계를 비교한다.','interface')
pdf('042.t01.r0[67]','need/read_status contract/axi','HBF 읽기','RRESP와 RUSER의 상태 및 패킷 종류 부호화를 비교한다.','interface')
pdf('042.t01.r0[89]|042.t01.r10','contract/axi need/read_sizes need/read_order','HBF 읽기','RID, RDATA와 마지막 비트의 버스트 내 귀속을 확인한다.','interface')
pdf('042.t01.r1[123]','need/write_answer contract/axi rule/write_status','HBF 쓰기','B 채널 상태, 사용자 필드와 응답 ID를 교차 확인한다.','interface')
for row,target in [('042.t02.r02','admin_feature'),('043.t01.r02','admin_feature'),('043.t01.r03','admin_erase'),('043.t01.r04','admin_log'),('043.t01.r06','admin_bist'),('043.t01.r07','zones'),('043.t01.r08','admin_ucie'),('043.t01.r09','reduced'),('043.t01.r11','admin_reg')]:
 pdf(row,'need/'+target+' need/types','HBF 관리 명령','행에 명시된 명령 코드와 AR/AW 방향, 실행 후 상태를 확인한다. 예약 코드도 대조한다.','interface')
pdf('05[456].t[0-9]+.r[0-9]+','contract/axi need/grades','AXI 인터페이스','AXI 신호별 폭과 방향을 해당 형상의 포트 선언과 대조한다. 폭 0은 선택 필드의 미사용 여부를 확인한다.','interface')
pdf('057.b01.s0[123]|057.b02.s01','need/read_order contract/read_cache','HBF 읽기','동일 ID와 서로 다른 ID에서 적중·미스가 섞일 때 응답 및 센스 순서를 확인한다.')
pdf('057.b03.s0[12]|057.b04.s01','contract/read_cache need/read_order','HBF 읽기','두 페이지의 적중 상태, 세 번째 요청과 밀어내기 시점, 순서 위반 방지를 확인한다.')
pdf('057.b0[56].s01','need/retry need/ecc need/read_status','HBF 읽기','고정정 오류와 UECC에서 호스트 및 장치 재시도를 나누고 중복 문구를 검토한다.')
pdf('058.b02.s0[12]|058.b03.s01','need/write_answer need/raw','HBF 쓰기','영속 저장 시점 이전에 응답이 나가지 않는지, 명령당 응답이 한 번인지 확인한다.')
pdf('058.b04.s02|058.b07.s0[13]|061.t01.r06','need/collect rule/write_status','HBF 쓰기','64 B 조각 수집과 4 KiB 완성, 타이머 경계에서 응답과 부분 데이터 폐기를 확인한다.')
pdf('058.b0[56].s01|058.b10.s01|061.t01.r07','need/write_order need/nand_cmd','HBF 쓰기','건너뛴 페이지와 블록 첫 페이지에서 쓰기 및 자동 소거의 순서를 본다.')
pdf('058.b0[89].s01|061.t01.r05','need/pending rule/writes_under_way','HBF 쓰기','보류 한도 직전·한도·한도 초과에서 ID 폭과 거부 상태를 확인한다.')
pdf('061.t01.r02','rule/write_error_response need/bad_blocks','HBF 오류 처리','주소 범위 초과 및 사용 불가 블록 쓰기 요청의 거부 응답을 확인한다.')
pdf('062.t01.r03','need/reduced rule/write_status','HBF 오류 처리','사용 불가 용량 보고와 퇴역 지도의 갱신을 비교한다.')
pdf('084.t01.r02','rule/reg_volt','사양 관리','전압 자릿값 설명 행이다. 인코딩 예와 함께 확인한다.','context')
pdf('084.t01.r0[34567]|084.b15.s0[12]|084.b09.s06','rule/reg_volt need/power_up','HBF 기동','전압 표의 32비트 값과 네 자리 수 표현을 왕복 변환해 비교한다.','interface')
pdf('084.b08.s01|084.b09.s0[12345]','rule/reg_vpr need/power_up need/always_on','HBF 기동','전압 표 포인터의 주소와 시작 및 끝 레지스터의 폭을 확인한다.','interface')
pdf('084.b11.s01','rule/reg_volt_ok need/power_up','HBF 기동','전원 준비 완료 쓰기와 리셋 순서를 확인한다.','interface')
pdf('084.b14.s01','need/cattrip need/power_up','열 관리','리셋 해제 뒤 CATTRIP 출력의 초기값·유지 구간을 확인한다.','interface')
pdf('106.b02.s03','need/wear need/mmio physical/lifetime','NAND 신뢰성','프로토콜 레지스터에서 내구 파라미터를 읽어 제품 보증치와 비교한다.')
pdf('117.b02.s02|117.b03.s0[1235]|118.b0[23].s01','need/zones need/wear','블록 관리','구역별 소거 횟수·크기와 호스트 교환 전제 조건, 데이터 보존을 확인한다.')
pdf('078.b1[01234].s01','need/ucie contract/axi','AXI over UCIe','HBF §6의 프로파일 항목이다. AoU 0.8 원문과 대조해 개별 시험을 정의한다. 기존 공통 문장에 직접 등록된 시험은 없다.','interface')
for r in data:
 if r['mapping']!='proposed' or r['page']:continue
 x=r['proposed_parent']; f=r['source'].split('/')[-1];l=int(r['locator'][1:].split('.')[0])
 def assign(keys,owner,method,k='interface'):
  revise(r,keys,k,owner,method)
 def add(keys,owner,method,k='interface'):assign(x+' '+keys,owner,method,k)
 if f=='soc.md':
  if 68<=l<=126:
   if l in (69,70): assign('npu/R17 compute/mesh','클록·메시','인접 및 장거리 링크를 구분해 넘겨받는 클록, 유효 신호, 타이밍 여유를 확인한다.','physical')
   elif l==68 or l in (79,83,84,85,86):assign('npu/R9 compute/mesh','메모리 평면','메모리 워드의 폭과 헤더 필드, 종류별 목적지 해석을 비교한다.')
   else:add('compute/mesh npu/R9','메시 설계','두 평면을 구분하고 패킷 형식, 경로별 크레딧과 목적지 수용 조건을 대조한다.')
  elif 129<=l<=144:
   if l==132:assign('arch/alternatives npu/R20','NPU 아키텍처','중간 SRAM 추가 효과와 비용을 비교한 가정이다.','basis')
   elif l==142:assign('npu/R2 compute/ring npu/R11','HBM 링','채널별 매핑과 링의 비트 폭, 크레딧, 쓰기 뒤 읽기 순서를 확인한다.')
   elif l==140:add('compute/ring npu/R11','HBM 제어기','포트 R과 K가 함께 동작할 때 우선순위와 모델별 대역폭을 확인한다.')
   else:add('compute/memory npu/R11','메모리 노드','주소에서 포트·위치로의 변환, 태그와 전송 비트를 메모리 노드 양쪽에서 대조한다.')
  elif l in (146,147):add('compute/group npu/R23','메모리 노드·펌웨어','같은 그룹의 번호와 참여자 수, 동시에 열린 레코드 한도와 스텝 경계의 번호 재사용을 확인한다. 태그 시험은 전송 순서와 교착을 보장하지 않는다.','functional')
  elif 149<=l<=153:
   if r['id']=='SOC.L152.3':assign('npu/R19 compute/dma','NPU 복구','읽기 불가 페이지의 위치를 남기고 요청을 재실행할 조건을 확인한다.','functional')
   elif l in (151,152):add('compute/dma npu/R21','NPU DMA','풀의 페이지 복사·이동과 갱신 순서를 확인한다. 전용 eng_copy의 완성 여부는 별도로 본다.')
   else:add('npu/R8 capacity','메모리 아키텍처','풀 사용, 레이어별 저장량, 문맥 길이와 트래픽 가정을 분리한다.','basis')
  elif l==190:assign('npu/R6 compute/vector','인덱스 검색','점수와 블록 순서, 선택 집합을 참조 모델과 비교한다.','functional')
  elif 198<=l<=202:add('contract/record_format compute/mesh','레코드 동기화','카운터 래핑·대기·완료 의존성을 바꾸고 반복 실행의 순서를 확인한다.','functional')
  elif 203<=l<=226:
   dest={220:'npu/R5 compute/attention',221:'npu/R6 compute/vector',222:'npu/R6 compute/vector',224:'compute/dma npu/R2',225:'npu/R3 compute/control',226:'npu/R16 compute/control'}.get(l,'npu/R3')
   assign(dest+' contract/record_format','펌웨어·명령 형식','발행한 레코드 필드와 소비하는 블록을 대조하고 정의되지 않은 비트 및 경계값을 확인한다.')
  elif 227<=l<=233:add('compute/attention npu/R15','어텐션 타일','타일 수용 형상과 명령 대기 시간을 분리해 확인한다.')
  elif 234<=l<=241:add('compute/vector','벡터 타일','벡터 명령의 피연산자·이동 폭·결과를 명령별 참조와 대조한다.')
  elif 242<=l<=264:add('compute/expert npu/R14','전문가 엔진','레이어 명령과 엔진 형상, 채널 데이터 흐름을 분리해 비교한다.')
  elif l==266:add('compute/bridge','다이 간 브리지','다이 간 양방향 전송량과 라우팅, 목적지 복원을 확인한다.')
  elif 267<=l<=269:assign('npu/R22 contract/record_format','호스트 인터페이스','호스트 접근과 명령 링의 형식을 검토한다. 호스트용 링크 구현은 별도 확인한다.')
  elif 270<=l<=283:
   if l==282:assign('npu/R19 need/retry compute/control','페이지 유실 처리','장치 및 호스트 재시도와 유실 이벤트 처리, 미구현 조건을 구분한다.','functional')
   else:add('compute/control','제어 CPU','부팅·MMIO·레코드 발행과 오류 처리의 펌웨어 동작을 구분해 확인한다.')
  elif 284<=l<=289:add('contract/record_format','모델 테이블','웨이브별 레코드를 생성해 필드와 의존성, 실행 형상 제한을 확인한다.')
  elif 290<=l<=294:add('compute/mesh layout/signoff','클록·리셋','클록 출처와 리셋 해제, 연결별 제약과 STA 대상 핀의 누락을 검사한다.','physical')
  elif 295<=l<=308:assign('npu/R20 layout/hierarchy npu/R18','NPU 배치','면적·타일 크기·배선 자원은 도면과 실제 면적 리포트에서 확인한다. 블록 주파수는 따로 판단한다.','physical')
 elif f in ('attn.md','notes_attn.md'):add('compute/attention','어텐션 설계','입력 형상과 정밀도, 주기별 동작을 타일 시험 형상과 대조한다.','functional')
 elif f=='engine.md':add('compute/expert','전문가 엔진','전문가 수, 정밀도와 데이터 배치 조건별로 엔진 시험 범위를 검토한다.','functional')
 elif f=='hbm.md':add('compute/ring','HBM 제어기','HBM 장치 모델과 RTL 범위를 구분해 포트별 조건을 확인한다.')
 elif f=='vec.md':add('compute/vector','벡터 타일','명령별 참조 결과 및 데이터 형식을 대조한다.','functional')
 elif f in ('ucie_adapter.md','ucie_adapter_pkg.sv','ucie.md'):
  owner='UCIe 어댑터'
  if f=='ucie_adapter_pkg.sv': key='format' if l in (40,69) else 'lsm' if l>=180 else 'replay'
  elif f=='ucie_adapter.md':key='format' if l<30 else 'replay' if l<80 or 135<=l<=140 else 'lsm'
  else:
   if l<37:
    assign('ops/source need/ucie','링크 사양 관리','기존 설계의 출처와 가정에 관한 기록이다. 규격 원문과 채택 버전을 확인한다.','context')
    continue
   key='interfaces' if l<=60 else 'logphy' if l<65 or 74<=l<82 else 'format' if l<=67 else 'replay' if l<=70 else 'lsm' if l<74 else ''
  if key:
   g={'format':'헤더와 유효 바이트, CRC 배치 및 오류 주입','replay':'전송 번호의 순환, ACK·NAK 유실 및 재전송 순서','lsm':'단방향 리셋, 재훈련 및 지연된 이전 응답의 폐기','interfaces':'FDI·RDI 방향, 유효 신호, 정지·재개 조건','logphy':'레인 정렬·시작 훈련과 복구'}[key]
   add('ucie/'+key,'UCIe PHY' if key=='logphy' else owner,g+' 조건을 내부 설계와 대조한다. 규격 준수 판정에는 UCIe 원문 확인이 필요하다.')
  else:add('ucie/logphy ucie/interfaces','링크 검증','PHY·어댑터 결합 시험 및 목표 수치의 측정 조건을 확인한다.','verify')
assert len(m)==len(data)==2137
anchors=calc()
with open(base/'mapwork/crosswalk.jsonl','w')as w:
 for r in data:
  i=r['id'];v=m[i];v.update(id=i,previous=r['proposed_parent'],source_sha=hashlib.sha256(r['text'].encode()).hexdigest())
  if i in anchors:
   start,end,qs=anchors[i];v['span']=[start,end]
   v['near']=[q['clause_id'] for q in qs if q['requirement_id'] in v['targets']]
  print(json.dumps(v,ensure_ascii=False),file=w)
print(collections.Counter(x['origin']for x in m.values()),collections.Counter(x['scope']for x in m.values()))
print('extra links',sum(len(x['targets'])-1 for x in m.values()),'shared location',sum(bool(x.get('near'))for x in m.values()))
print('unused',new.keys()-{k for x in m.values()for k in x['targets']})
