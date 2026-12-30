// Read-only database views. Cross-references never change a requirement decision.
const KB=D.kb, kbGuide=id=>KB.guides.find(x=>x.id===id), kbReg=s=>KB.regs.find(x=>x.symbol===s);
const kbAction=(view,id,text,style='tag')=>btn(e(text),`onclick="go('${view}','${id}')"`,style);
const kbField=k=>KB.fields.filter(x=>x.symbol===k);
const kbFind=(a,term)=>a.join(' ').toLowerCase().includes(term.trim().toLowerCase());
const kbChip=(name)=>kbAction('REG',name,name,'tag kb-mono');
const kbTask=id=>kbAction('FW',id,kbGuide(id).title);
const kbHex=n=>'0x'+n.toString(16).toUpperCase();
const kbSpace={box:'메일박스',fault:'장애 로그',table:'실행 테이블',HBF:'HBF 채널',AON:'HBF 상시 전원'};
const kbArea=space=>kbSpace[space]||'CPU · '+space;
const kbRefs=id=>{
 let tasks=KB.links.filter(x=>x.ip_id===id).map(x=>kbTask(x.guide)),regs=KB.regs.filter(x=>x.ip_id===id);
 if(!tasks.length&&!regs.length)return '';
 return `<div class="kb-back">FW 참조 &nbsp;${tasks.join(' ')} ${regs.length?btn('관련 주소·필드 '+regs.length+'개 ↗',"onclick=\"kbIpRegs('"+id+"','"+regs[0].symbol+"')\"",'tag') :''}</div>`
};
function kbIpRegs(id,symbol){go('REG',symbol,{q:id})}
const kbGroup=(name,desc='')=>`<div class="kb-heading"><h2>${name}</h2><span>${desc}</span></div>`;
const kbGrid=(cols,records)=>`<table class="kb-table"><thead><tr>${cols.map(c=>`<th>${c}</th>`).join('')}</tr></thead>
<tbody>${records.map(row=>`<tr>${row.map((x,i)=>`<td data-label="${cols[i]}"><div>${x}</div></td>`).join('')}</tr>`).join('')}</tbody></table>`;
const kbMetric=(label,n,desc)=>`<div class="kb-number"><div>${label}</div><strong>${n}</strong><span>${desc}</span></div>`;
const kbBand=(key,title,tail)=>`<div class="kb-band"><div><div class="kb-id">${key}</div><h1>${title}</h1></div><div class="kb-meta">${tail}</div></div>`;
function kbHardware(domain){
 go('AC','',{domain});
 $('ac-result').value='hardware'; $('ac-result').dispatchEvent(new Event('change'))
}
function kbSoc(){
 let total=k=>KB.progress.reduce((n,x)=>n+x[k],0),n=total('total'),m=total('implemented'),v=total('verified');
 let runs=KB.runs.filter(x=>x.suite==='integrated'),passed=a=>a.filter(x=>x.passed).length+' / '+a.length;
 let stage=k=>KB.layout.filter(x=>x.stage===k).length, count=k=>KB.tests.filter(x=>x.target===k);
 let bar=(x,z,cls)=>`<div class="kb-rate"><div><b>${x} / ${z}</b><span>${(100*x/z).toFixed(1)}%</span></div><div class="kb-track"><i class="${cls}" style="width:${100*x/z}%"></i></div></div>`;
 let domains=['HBF','NPU','UCIe','NAND','TSV','SYS'].map(k=>KB.progress.find(x=>x.domain===k));
 let statuses=kbGrid(['분야','구현 경로 확인','검증 충족','일부 구현','미구현','미확인','미채택','차단'],domains.map(x=>[
    btn(x.domain+' ↗',`onclick="kbHardware('${x.domain}')"`,'kb-domain'),bar(x.implemented,x.total,'kb-blue'),bar(x.verified,x.total,'kb-green'),
    x.partial,x.absent,x.unconfirmed,x.deferred,x.blocked?badges('failed',x.blocked+'건'):'0']));
 let blocker=x=>`<div class="kb-block"><div>${badges('failed',x.domain)} ${sdLink(x.ip_id,x.ip_id+' ↗')}<b> ${e(x.title)}</b></div><div class="kb-why">${e(x.decision_reason)}</div>
   <details><summary>후속 업무 · ${e(x.proposed_owner)} 담당 제안</summary><p>${e(x.next_action)}</p>${acJump(x.ip_id)}</details></div>`;
 let packageRows=suite=>kbGrid(['모델','시드','연산 다이 간 PHY','읽은 페이지','대조한 값','결과'],KB.runs.filter(x=>x.suite===suite).map(x=>[e(x.model)+(x.model==='demo_a'?' · MiniMax':' · DeepSeek'),x.seed,x.compute_phy==='real'?'브리지 RTL':'모델',fmt(x.pages_read),fmt(x.values_checked),acStatus(x.passed?'pass':'blocked')]));
 $('app').innerHTML=`<div class="kb" id="kb-soc">
 ${kbBand('PROJECT  /  SOC','SoC 개발 현황',`설계 기준 ${mono(KB.build.design_sha.slice(0,12))}<br>요구사항과 저장된 시험의 읽기 전용 스냅샷`)}
 <div class="kb-numbers">${kbMetric('하드웨어 요구사항',n,'6개 분야 · 모델 전용 1개 제외')}
 ${kbMetric('구현 경로 확인',m+' / '+n,(100*m/n).toFixed(1)+'% · 일부 구현 '+total('partial')+'건 별도')}
 ${kbMetric('검증 충족',v+' / '+n,(100*v/n).toFixed(1)+'% · 검증 공백 '+total('gaps')+'건')}
 ${kbMetric('검증 차단',total('blocked'),'결함 또는 실행 조건 확인 필요')}</div>
 <div class="kb-jump"><b>바로 가기</b> ${kbAction('ALL','','통합 검색')} ${kbAction('FW','boot','FW 기동 절차')} ${kbAction('FW','dma','DMA 복사와 오류')} ${kbChip('DMA_DONE')} ${kbAction('SDD','E01','소거 경로')} ${kbAction('AC','','합격 기준 전체')}</div>
 <div class="kb-split"><section class="kb-card">
 ${kbGroup('분야별 요구사항','분야를 누르면 하드웨어 항목을 엽니다')}
 ${statuses}<p class="kb-note">미채택 ${total('deferred')}건을 포함합니다. 검증 차단과 구현 상태는 겹칠 수 있습니다. 부분 구현에는 완료 점수를 주지 않습니다. 승인 시스템은 미연동이며 검증 충족률은 제품 완성률과 다릅니다.</p></section>
 <section class="kb-card kb-risk">${kbGroup('먼저 확인할 항목',KB.blocked.length+'건')}<div class="kb-scroll">${KB.blocked.map(blocker).join('')}</div></section></div>
 <div class="kb-split"><section class="kb-card">${kbGroup('축소 모델 패키지 시험',passed(runs)+' 통과 · 기존 기록')}
 <p>연산 다이 2개 · CPU 2개 · HBF 4스택 × 16채널. CPU0은 PLAY, CPU1은 RAW를 수행합니다. 두 모델 모두 축소형입니다.</p>
 ${packageRows('integrated')}<p class="kb-note">축소 구성에서 브리지 RTL 또는 모델을 사용했습니다. HBF PHY, HBM과 NAND는 모델입니다. 전체 크기 모델 실행과 성능·열·실리콘 검증은 남아 있습니다.</p>
 <div class="line">${file(runs[0].source,'통합 시험 원본 ↗')} ${kbAction('PKG','','패키지 시험 이력')}</div>
 <details><summary>이전 분산 실험 비교 · CPU1 유휴</summary>${packageRows('distributed')}${file('results/soc_distributed.json')}</details></section>
 <div class="kb-stack"><section class="kb-card">${kbGroup('펌웨어 시험','요구사항 판정과 별도')}
 <div class="kb-pair"><span>가상 보드 · 시드 1</span><b>${passed(count('virtual'))}</b></div>
 <div class="kb-pair"><span>DMA 레지스터 RTL</span><b>${passed(count('dma_regs'))}</b></div>
 <p class="kb-note">패키지 시험과 동일한 ctl.bin 및 rom.hex 해시입니다. 포괄적인 SoC 검증은 진행 중입니다.</p>
 ${kbAction('FW','mail','명령과 시험 근거 ↗')}</section>
 <section class="kb-card">${kbGroup('물리 설계 기록','설계 문서 기준')}
 <b>블록 승인 기록 ${stage('accepted')} / ${KB.layout.length}</b>
 <p>클록 트리 ${stage('clock tree')} · 배선 작성 ${stage('wires drawn')} · 라우팅 ${stage('routed')}</p>
 <p class="kb-note">개별 블록 기록이며 다이 전체의 타이밍·DRC·LVS 승인을 뜻하지 않습니다.</p>
 <details><summary>블록별 단계와 실행명</summary>${kbGrid(['블록','단계','실행명'],KB.layout.map(x=>[file('docs/layout_state.md:'+x.line_number,x.block),e(x.stage),e(x.run_name)]))}</details></section></div></div></div>`
 bookmark('DEV')
}

function kbEvidence(guide){
 let tests=KB.evidence.filter(x=>x.guide===guide).map(x=>KB.tests.find(y=>y.id===x.test));
 return `${kbGroup('관련 시험',tests.length+'건 · 중복 연결 가능')}
 <p class="kb-note">가상 보드는 CPU와 장치를 모델로 대체한 펌웨어 시험입니다. RTL 시험은 dma_regs 단독입니다. 업무에 연결한 시험만으로 IP 합격을 판정하지 않습니다.</p>
 ${tests.length?tests.map(x=>`<details><summary>${x.target==='virtual'?'가상 보드 · 시드 '+x.seed:'RTL · DMA'} &nbsp; ${mono(x.id)} &nbsp; ${acStatus(x.passed?'pass':'failed')}</summary>
 <p>${e(x.observation)}</p>${x.target==='virtual'?file(x.source):mono(x.source)}<br><small>${x.target==='virtual'?'ctl.bin':'dma_regs.sv'} SHA-256 · ${mono(x.artifact_sha256)}</small></details>`).join(''):
 `<p>이 가이드에 연결한 FW 단독 시험은 없습니다. 아래 SDD에서 자동 소거와 관리 명령의 검증 범위를 따로 확인하세요.</p>`}`
}
function kbIpTable(ids){
 return kbGrid(['IP 요구사항','구현','검증','연결'],ids.map(id=>{
   let r=acById.get(id);
   return [`${mono(id)}<br><b>${e(r.title)}</b>`,e(acImpl[r.impl]),acStatus(r.verdict),sdLink(id,'SDD ↗')+' '+acJump(id,'조건 ↗')]
 }))
}
function kbFw(){
 let current=kbGuide(cur)||KB.guides[0],bi=KB.build;
 $('app').innerHTML=`<div class="kb" id="kb-fw">
 ${kbBand('FIRMWARE  /  CONTROL CPU','FW 지식 베이스',`RV32 · ctl.bin ${fmt(bi.program_bytes)} B · ROM ${fmt(bi.boot_bytes)} B<br>box_t ${bi.box_bytes} B · table_t ${bi.table_bytes} B · fault_t ${bi.fault_bytes} B`)}
 <div class="kb-jump"><label for="kb-search"><b>업무 검색</b></label><input id="kb-search" autocomplete="off" placeholder="CMD_LOAD, E_FLASH, ECC, need/retry">
 ${kbAction('REG','box.cmd','메일박스 주소')} ${kbChip('DMA_ERR_PAGE')} ${kbChip('BUCC')} ${kbAction('DEV','','SoC 현황 ↗')}</div>
 <div class="kb-browser"><aside class="kb-card" id="kb-tasks"></aside><div id="kb-task"></div></div>
 <section class="kb-card">${kbGroup('인터페이스 참조','명령 7개에는 대기값 CMD_NONE이 포함됩니다')}
 <details id="kb-api"><summary>명령·상태·오류 코드 전체 ${KB.api.length}개</summary>${kbCommands(KB.api)}</details>
 <details><summary>HBF Read·Write 응답 예시</summary>${kbResponses(KB.responses)}</details>
 <details><summary>인터럽트, 패킷 종류와 주요 상수</summary>${kbGrid(['기호','값','16진수'],KB.constants.map(x=>[mono(x.symbol),x.value,mono(kbHex(x.value))]))}${file('sw/ctl/hal.h')} · ${file('sw/ctl/box.h')} · ${file('sw/ctl/ctl.h')}</details>
 <details><summary>빌드 식별과 실행 환경</summary><p>${e(bi.compiler)} · ${e(bi.target)}</p><p>ctl.bin · ${mono(bi.program_sha256)}<br>rom.hex · ${mono(bi.rom_hex_sha256)}</p><p>${e(bi.verilator)}<br>tb_fw_dma.sv · ${mono(bi.bench_sha256)}</p>${file('sw/ctl/build.py')}</details>
 </section></div>`;
 function matches(g,q){
   return kbFind([g.id,g.title,g.summary,g.sources,
    ...KB.steps.filter(x=>x.guide===g.id).flatMap(x=>[x.title,x.instruction]),
    ...KB.api.filter(x=>x.guide===g.id).flatMap(x=>[x.symbol,x.detail,x.title]),
    ...KB.links.filter(x=>x.guide===g.id).map(x=>x.ip_id),
    ...KB.refs.filter(x=>x.guide===g.id).map(x=>x.symbol),
    ...KB.evidence.filter(x=>x.guide===g.id).map(x=>x.test)],q)
 }
 function paint(){
  let q=$('kb-search').value,gs=KB.guides.filter(g=>matches(g,q));
  if(!gs.includes(current))current=gs[0];
  $('kb-tasks').innerHTML=`<div class="kb-label">업무 절차 · ${gs.length} / ${KB.guides.length}</div>`+
    gs.map(g=>btn(`<b>${e(g.title)}</b><span>${e(g.summary)}</span>`,`data-guide="${g.id}" aria-pressed="${g===current}"`,'kb-choice')).join('');
  $('kb-tasks').querySelectorAll('[data-guide]').forEach(b=>b.onclick=()=>{current=kbGuide(b.dataset.guide);paint();kbScroll('kb-task')});
  if(!current){
    $('kb-task').innerHTML='<div class="kb-card">검색 결과가 없습니다. 명령 이름이나 IP ID를 확인하세요.</div>';return
  }
  let g=current.id,api=KB.api.filter(x=>x.guide===g),op={read:'Read',write:'Write'}[g];
  let ids=KB.links.filter(x=>x.guide===g).map(x=>x.ip_id);
  $('kb-task').innerHTML=`<section class="kb-card"><div class="kb-id">CONTROL CPU / ${g.toUpperCase()}</div><h2>${e(current.title)}</h2><p>${e(current.summary)}</p>
   <div class="kb-chips">${KB.refs.filter(x=>x.guide===g).map(x=>kbChip(x.symbol)).join(' ')}</div>
   <ol class="kb-steps">${KB.steps.filter(x=>x.guide===g).map(x=>`<li><b>${e(x.title)}</b><div>${e(x.instruction)}</div>${file(x.source)}</li>`).join('')}</ol>
   <div class="kb-note">코드 근거 &nbsp; ${current.sources.split(' ').map(x=>file(x)).join(' · ')}</div>
   ${api.length?kbGroup('관련 명령과 상태')+kbCommands(api):''}
   ${op?kbGroup('HBF '+op+' 응답 예시')+kbResponses(KB.responses.filter(x=>x.operation===op)):''}
   </section><section class="kb-card">${kbGroup('요구사항 추적',ids.length+'건 · 연관 항목')}${kbIpTable(ids)}</section>
   <section class="kb-card">${kbEvidence(g)}</section>`;
  bookmark('fw/'+g)
 }
 $('kb-search').oninput=paint; paint()
}
function kbCommands(a){
 return kbGrid(['종류','코드','값','동작과 대응'],a.map(x=>[({CMD:'명령',B:'상태',E:'결과'})[x.family],
    kbAction('FW',x.guide,x.symbol,'tag kb-mono'),x.value,`<b>${e(x.title)}</b> · ${e(x.detail)} ${file(x.source,'근거 ↗')}`]))
}
function kbResponses(a){
 return `<p class="kb-note">HBF 사양의 응답 예시입니다. E_* 및 DMA 오류 값과 별도로 해석하세요. 실제 구현·검증 상태는 IP 링크를 확인하세요.</p>`+
  kbGrid(['동작','응답','해석','근거'],a.map(x=>[x.operation,mono(kbHex(x.status)),e(x.meaning),sdLink(x.ip_id,x.ip_id)]))
}
function kbScroll(id){if(matchMedia('(max-width:850px)').matches)$(id).scrollIntoView({block:'start'})}


function kbRegisters(){
 let item=kbReg(cur)||kbReg('DMA_DONE'),spaces=uniq(KB.regs.map(x=>x.space));
 $('app').innerHTML=`<div class="kb" id="kb-reg">
 ${kbBand('FIRMWARE  /  ADDRESS MAP','레지스터와 ABI',`레지스터 정의 ${KB.regs.filter(x=>!x.symbol.includes('.')).length} · 구조체 항목 ${KB.regs.filter(x=>x.symbol.includes('.')).length}<br>오프라인 값 해석 · 장치 접근 없음`)}
 <div class="kb-jump"><label for="kb-search"><b>주소 검색</b></label><input id="kb-search" placeholder="0x3000002C, BUCC.EN, box.done" autocomplete="off">
 ${select('kb-area',spaces,'',Object.fromEntries(spaces.map(x=>[x,kbArea(x)])),'전체 주소 공간')}
 <label><input type="checkbox" id="kb-risk"> 부작용 표시 항목</label>
 ${btn('초기화','id="kb-clear"','tag')} ${kbAction('FW','mail','FW 가이드 ↗')}</div>
 <div class="kb-browser"><aside class="kb-card"><div id="kb-hits" class="kb-label"></div><div class="kb-picker" id="kb-regs"></div></aside><div id="kb-item"></div></div></div>`;
 function paint(){
  let q=$('kb-search').value.trim(),s=$('kb-area').value,risk=$('kb-risk').checked;
  let addr=/^\+?0x[0-9a-f]+$/i.test(q)?Number.parseInt(q.replace('+',''),16):null;
  let found=KB.regs.filter(r=>{
   if((s&&r.space!==s)||(risk&&!r.caution))return false;
   if(addr!==null)return r.address===addr;
   if(acById.has(q.toLowerCase()))return r.ip_id===q.toLowerCase();
   if(acById.has(q))return r.ip_id===q;
   return !q||kbFind([r.symbol,r.location,r.ip_id,r.effect,r.access,r.caution,kbArea(r.space),
     ...kbField(r.symbol).flatMap(f=>[r.symbol+'.'+f.name,f.meaning])],q)
  });
  item=found.find(r=>r.symbol.toLowerCase()===q.toLowerCase())||(found.includes(item)?item:found[0]);
  $('kb-hits').textContent=found.length+' / '+KB.regs.length+' · 기준 주소 / 오프셋';
  $('kb-regs').innerHTML=found.map(r=>btn(`<b>${e(r.symbol)}</b><span>${e(kbArea(r.space))} · ${e(r.location)}</span>`,
    `data-reg="${r.symbol}" aria-pressed="${item===r}"`,'kb-choice kb-mono')).join('');
  $('kb-regs').querySelectorAll('[data-reg]').forEach(b=>b.onclick=()=>{item=kbReg(b.dataset.reg);paint();kbScroll('kb-item')});
  let choice=$('kb-regs').querySelector('[aria-pressed=true]');
  if(choice){
   let pane=$('kb-regs'),y=choice.offsetTop-pane.scrollTop;
   if(y<0||y+choice.offsetHeight>pane.clientHeight)pane.scrollTop=choice.offsetTop
  }
  if(!item){$('kb-item').innerHTML='<div class="kb-card">일치하는 항목이 없습니다. 배열의 첫 주소나 심볼로 검색하세요.</div>';return}
  let r=item,k=r.symbol,fs=kbField(k),tasks=KB.refs.filter(x=>x.symbol===k).map(x=>x.guide);
  if(!tasks.length)tasks=KB.links.filter(x=>x.ip_id===r.ip_id).map(x=>x.guide);
  let off=['HBF','AON','table','fault'].includes(r.space),abi=k.includes('.');
  let address=off?'바이트 오프셋':r.space==='box'?'RAM 주소':'CPU 기준 주소';
  let wide=r.size_bytes*8,loc=off?(r.space==='HBF'?'채널 MMIO · LINK_START[30]=1':r.space==='AON'?'상시 전원 · LINK_START[30]=0':r.space+'_t 내부 위치'):'계산된 첫 주소';
  let controls=r.space==='LINK'?`<div class="kb-pair"><label for="kb-chan">로컬 채널 0–31</label><input id="kb-chan" type="number" min="0" max="31" value="0">
    ${r.stride.includes('0x10k')?'<label for="kb-lane">레인 0–3</label><input id="kb-lane" type="number" min="0" max="3" value="0">':''}
    <output id="kb-addr"></output></div>`:'';
  $('kb-item').innerHTML=`<section class="kb-card"><div class="kb-id">${e(kbArea(r.space))}</div>
    <div class="line"><h2 class="kb-mono">${e(k)}</h2>${badges('blue',r.access)} ${r.caution?badges('failed',r.caution):''}</div>
    <div class="kb-loc"><div>${address}<strong>${e(r.location)}</strong><small>${loc}</small></div><div>크기<strong>${r.size_bytes} B</strong><small>${e(r.stride||'단일 정의')}</small></div>
    <div>${abi?'자료형':'리셋'}<strong>${e(abi?r.access:r.reset_value??(r.space==='HBF'?'필드 참조':'미확정·동적'))}</strong></div></div>
    ${controls}<p class="${r.caution?'kb-warning':'kb-note'}">${e(r.effect)}</p>
    ${fs.length?`<div class="kb-jump"><label for="kb-word"><b>저장한 값 해석</b></label><input id="kb-word" autocomplete="off" maxlength="${Math.max(40,wide)}" placeholder="${k==='DMA_DONE'?'0x80038104':'0x 접두어 또는 10진수'}">
     ${k==='DMA_DONE'?btn('예시 입력','id="kb-example"','tag'):''}<small id="kb-err" role="status"></small></div>
     <div id="kb-bits"></div><p class="kb-note">표에 없는 비트는 추정하지 않습니다. 미지정 리셋 값은 0으로 간주하지 마세요. RO 읽기 · RW 읽기/쓰기 · WO 쓰기 · W1C 1로 해제 · W0C 0으로 해제 · W1S 1로 설정</p>`:''}
    <div class="line">근거 ${file(r.source)} ${file(r.declaration)} ${r.spec_line?src(Q.hbf+(Q.linepg[r.spec_line]?'#page='+Q.linepg[r.spec_line]:''),'HBF 사양 L'+r.spec_line):''}</div></section>
    <section class="kb-card">${kbGroup('관련 업무와 요구사항','탐색용 연결')}<div class="kb-chips">${tasks.map(kbTask).join(' ')}</div>
    ${kbIpTable([r.ip_id])}<p class="kb-note">연결된 IP 판정은 이 주소의 개별 기능을 보증하지 않습니다.</p></section>`;
  function decode(){
    let input=$('kb-word').value.trim(),v=null,msg='';
    if(input){
      if(!/^(?:0x[\da-f]+|[0-9]+)$/i.test(input))msg='16진수 또는 음이 아닌 정수를 입력하세요.';
      else if(BigInt(input)>=(1n<<BigInt(wide)))msg=wide+'비트 범위를 벗어났습니다.';
      else v=BigInt(input)
    }
    $('kb-err').textContent=msg;
    $('kb-bits').innerHTML=kbGrid(['비트','필드','접근','리셋','값','정의'],fs.map(f=>{
     let out=v===null?null:(v>>BigInt(f.lo))&((1n<<BigInt(f.hi-f.lo+1))-1n);
     return [mono(f.hi===f.lo?String(f.hi):f.hi+':'+f.lo),mono(f.name),e(f.access||'—'),e(f.reset_value??'—'),
       out===null?'—':`<b class="kb-val">${out}</b><br>${mono(kbHex(out))}`,e(f.meaning||'—')]
    }))
  }
  if(fs.length){
   $('kb-word').oninput=decode;decode();
   if($('kb-example'))$('kb-example').onclick=()=>{$('kb-word').value='0x80038104';decode()}
  }
  if(controls){
   function calc(){
    let c=$('kb-chan'),k=$('kb-lane');
    $('kb-addr').textContent=c.value!==''&&c.validity.valid&&(!k||(k.value!==''&&k.validity.valid))?
     kbHex(r.address+65536*Number(c.value)+16*Number(k?.value||0)):'채널·레인 범위 확인'
   }
   $('kb-chan').oninput=calc;if($('kb-lane'))$('kb-lane').oninput=calc;calc()
  }
  bookmark('reg/'+k)
 }
 $('kb-clear').onclick=()=>{ $('kb-area').value=$('kb-search').value='';$('kb-risk').checked=false;paint() };
 $('kb-search').value=qq;$('kb-search').oninput=$('kb-area').onchange=$('kb-risk').onchange=paint;paint()
}
function kbView(){
 if(tab==='DEV')kbSoc();else if(tab==='FW')kbFw();else kbRegisters()
}

function kbSearch(q){
 let panel=$('kb-matches'),terms=q.trim().toLowerCase().split(/\s+/);
 if(!q.trim()){panel.innerHTML=`<div class="kb-jump">아래 검색창에서 IP, FW 절차·주소, 시험과 기존 자료를 함께 조회하세요. ${kbAction('REG','LINK_STATUS','LINK_STATUS')} ${kbAction('FW','dma','DMA 복사')}</div>`;return}
 let hits=KB.index.map(x=>({...x,score:terms.every(t=>x.label.toLowerCase().includes(t))?0:1}))
   .filter(x=>terms.every(t=>kbFind([x.label,x.body],t))).sort((a,b)=>a.score-b.score);
 const kind={fw:'FW',sdd:'SDD',reg:'REG'};
 let html=hits.map(x=>{
  let i=x.target.indexOf('/'),view=kind[x.target.slice(0,i)],key=x.target.slice(i+1);
  return kbAction(view,key,x.kind+' · '+x.label)
 });
 panel.innerHTML=`<div class="kb-back">지식 베이스 ${hits.length}건 &nbsp;${html.slice(0,6).join(' ')}
 ${hits.length>6?`<details><summary>나머지 ${hits.length-6}건</summary>${html.slice(6).join(' ')}</details>`:''}</div>`
}
