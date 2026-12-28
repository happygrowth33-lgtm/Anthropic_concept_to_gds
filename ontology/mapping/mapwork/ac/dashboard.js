// Decisions come from the same SQLite snapshot that produces the CSVs.
const AC=D.acceptance, acImpl={full:'경로 확인',partial:'일부 구현',deferred:'미채택',absent:'미구현',unknown:'미확인',model:'모델 전용'};
const acSearch=new Map(AC.rows.map(r=>[r.id,JSON.stringify(r).toLowerCase()]));
const acById=new Map(AC.rows.map(r=>[r.id,r]));
function acStatus(s){
 return badges(({pass:'pass',blocked:'failed',failed:'failed',deferred:'muted'})[s]||'gap',AC.states[s]||s)
}
function acBar(c,label,n,p,kind){
 return `<div class="ac-stat"><span>${label}</span><span class="ac-num">${n} / ${c.total}</span><strong>${p.toFixed(1)}%</strong></div>
 <div class="ac-rail"><i class="${kind}" style="width:${p}%"></i></div>`
}
function acCard(s){
 let d=s.domain,scope=k=>AC.scopes.find(i=>i.domain===d&&i.scope===k);
 let m=d==='NPU'?scope('hardware'):s;
 let sub=d==='NPU'?'하드웨어 요구사항':d==='HBF'?'기능 묶음 · 보류 포함':'프로젝트 링크 조건';
 let note=d==='NPU'?`R8 모델 포함 시 검증 ${s.verified}/${s.total} · ${s.verification_pct}%`:
 d==='HBF'?`채택 ${scope('active').total}개 기준 · 구현 ${scope('active').implementation_pct}% / 검증 ${scope('active').verification_pct}%`:
 'HBF 연동 범위 · 표준 전체 준수율 미산정';
 return `<button class="ac-card" data-domain="${d}" aria-pressed="false">
 <span class="ac-heading"><b>${d}</b> ${sub}<span class="grow"></span>↘</span>
 ${acBar(m,'구현 경로',m.implemented,m.implementation_pct,'design')}
 ${acBar(m,'검증 충족',m.verified,m.verification_pct,'proof')}
 <span class="ac-foot">${note}</span></button>`
}
function acRow(r){
 let done=r.children.filter(x=>x.result==='pass').length, key=r.id;
 return `<details class="ac-row" data-key="${e(key)}">
 <summary><span class="ac-title"><small>${e(key)}</small>${e(r.title)}</span>
 <span>${badges(r.impl==='full'||r.impl==='model'?'blue':'muted',acImpl[r.impl])}</span>
 <span>${acStatus(r.verdict)} ${r.domain==='UCIe'||!r.children.length?'':`<small>${done}/${r.children.length}</small>`}</span>
 <span class="ac-why">${e(r.why)}</span></summary><div class="ac-more"></div></details>`
}
function acProbe(pr){
 let [run,t,state,v,min]=pr;
 return `<div class="ac-proof">${acStatus(state)} ${mono(run+' · '+t)} ${min==null?'':`<b>${v??'측정 누락'} / 하한 ${min}</b>`}</div>`
}
function acDetails(r){
 let k=r.id, d=r.domain;
 let ref=r.clause?src(Q.hbf+'#page='+Q.linepg[r.clause],r.source):file(r.source);
 let runs=uniq(r.children.flatMap(c=>c.probes.map(pr=>pr[0])));
 let children=r.children.map(c=>{
   let links='';
   if(c.id.startsWith('clause/'))links=src(Q.hbf+'#page='+Q.linepg[c.id],'PDF '+Q.linepg[c.id]+'쪽 ↗');
   else if(c.id.startsWith('SOC.')||c.id.startsWith('HBF07.'))links=btn('매핑 ↗',`onclick="go('MAP','',{q:'${c.id}'})"`,'link');
   if(k==='need/ucie')links+=list(AC.rows.filter(t=>t.clause===c.id).map(t=>acJump(t.id,t.id+' ↗')));
   let baseline=uniq(c.baseline.map(([t,f,hash,cmd])=>`<div class="ac-proof">${file(t.slice(5))} · ${file(f)} · ${mono(hash)}<br>${mono(cmd)}</div>`));
   return `<div class="ac-condition"><div>${acStatus(c.result)} ${mono(c.id)} ${links}</div>
   <div>${e(c.text)}<div class="tiny">${e(c.basis)}</div>
   ${list(c.probes.map(acProbe))}${baseline.length?detail('입력 일치 시험 '+baseline.length+'건',list(baseline)):''}</div></div>`
 }).join('');
 let code=list(r.anchors.map(([path,n,line])=>`<div class="ac-loc">${file(path+':'+n)}<code>${e(line.length>240?line.slice(0,240)+'…':line)}</code></div>`));
 let source=detail('구현 및 검토 위치 '+r.anchors.length+'곳',code||'검토한 구현 경로 없음',false);
 let evidence=list(runs.map(run=>{
    let t=AC.runs[run];
    return detail('실행 기록 · '+run,`${mono(t.path)}<br>${mono(t.command)}<br>입력 ${mono(t.inputs)}<br>SHA-256 ${mono(t.sha256)}`)
 }));
 let extra=k==='npu/R3'?modelChecks():k==='npu/R8'?note('32행·4채널 엔진 벤치의 192 GB/s를 입력했습니다. M4 전문가 24개, V4.1-Flash 96개이며 대체 블록이 있습니다. 이 결과는 체인 모델에만 적용합니다.'):'';
 return `<section class="ac-decision">
 <div class="line">${ref} ${tag(r.trace,'사양과 기존 시험 ↗')}
 ${d==='UCIe'?file(G[r.clause].loc,'저장소 조항 ↗'):btn('연결 후보 ↗',`onclick="go('MAP','',{parent:'${r.trace}'})"`,'tag')}
 ${k==='need/ucie'?btn('링크 조건 17개 ↗',`onclick="go('AC','',{domain:'UCIe'})"`,'tag'):''}</div>
 <div class="ac-pair"><div><b>합격 기준</b><p>${e(r.criterion)}</p></div>
 <div><b>구현 검토</b><p>${e(r.observation)}</p></div></div>
 ${source}${extra}
 ${children?'<h3>세부 조건과 근거</h3>'+children:'<p class="sub">세부 시험이 등록되지 않았습니다.</p>'}
 ${evidence}</section>`
}
function acJump(id,text='합격 기준 ↗'){
 return btn(text,`onclick="go('AC','${id}')"`,'tag')
}
function acExport(rows){
 let quote=v=>'"'+String(v??'').replaceAll('"','""')+'"';
 let lines=[['ID','분야','요구사항','사양','합격 기준','구현 판정','구현 검토','근거 위치','검증 판정','사유','근거 커밋'],...rows.map(r=>[r.id,r.domain,r.title,r.source,r.criterion,acImpl[r.impl],r.observation,r.anchors.map(a=>a[0]+':'+a[1]).join(' | '),AC.states[r.verdict],r.why,D.sha])];
 let link=document.createElement('a');
 link.download='acceptance-'+rows.length+'.csv';
 link.href=URL.createObjectURL(new Blob(['\uFEFF'+lines.map(row=>row.map(quote).join(',')).join('\r\n')],{type:'text/csv;charset=utf-8'}));
 link.click();setTimeout(()=>URL.revokeObjectURL(link.href),1500)
}
function acView(){
 let active=cur&&acById.get(cur), domain=active?.domain||idom, focus=active?.id, rows=[];
 let hbf=AC.rows.filter(r=>r.domain==='HBF').flatMap(r=>r.children);
 let model=acById.get('npu/R8');
 let actions={pass:'검증 충족',unmet:'검증 미충족',next:'구현 확인 · 검증 미충족',blocked:'결함·실행 차단',hardware:'하드웨어만',active:'미채택 제외'};
 $('app').innerHTML=`<div class="ac">
 <div class="ac-grid">${list(AC.summary.map(acCard))}</div>
 <div class="ac-guide"><div><strong>산정 기준</strong> &nbsp; 구현은 필수 RTL·펌웨어 경로를 코드에서 확인한 비율입니다. 검증은 같은 분모에서 모든 필수 조건에 유효한 근거가 있고 차단 사유가 없는 비율입니다.</div>
 ${detail('범위와 증거 확인',`<p>동일 가중치로 집계합니다. 부분 구현·미확인은 구현 분자에서 제외합니다. 구현 검토는 구조를 판정하며 성능, 전체 칩 동작, 제품 승인에는 각각 별도 근거가 필요합니다.</p>
 <p><b>HBF</b> 50개 중 미채택 옵션 7개를 포함합니다. 세부 문장 중 ${hbf.filter(c=>c.result==='pass').length}/${hbf.length}개에 근거가 있습니다. 미지원 명령 거절 시험만 통과한 기능은 충족으로 올리지 않습니다. 저장된 결과에 쓰기 재실행과 아래 링크 시험을 반영했습니다.</p>
 <p><b>NPU</b> R1~R23의 79개 세부 조건을 연결했습니다. 하드웨어 22개와 체인 모델 1개를 구분합니다. R8 모델 판정은 ${acStatus(model.verdict)} ${acJump(model.id,'측정점 6개 보기 ↗')} 축소 모델 통과만으로는 전체 하드웨어 조건을 충족하지 않습니다.</p>
 <p><b>UCIe</b> HBF에 포함된 링크 조항 13개 중 프로파일 조항 하나를 다섯 개로 나눴습니다. 어댑터 기능 45건, 프로토콜 연동 16건, 협상 거부 2건 중 조건별 지정 시험을 사용합니다. UCIe 3.0과 AoU 0.8 전체는 미대조 상태입니다. 분야 간 중복이 있어 전체 합산율을 산출하지 않습니다.</p>
 <p>평가 기준은 검토안입니다. 원문 검토 후보 ${fmt(candidates.length)}건과 미연동 상태인 최종 승인은 따로 관리합니다. HBF 사양·NPU 설계서 탭은 재평가 전 기준 자료입니다.</p>`)}</div>
 <div class="ac-list">
 <div class="line ac-tools"><h2 id="ac-name"></h2><span id="ac-total" class="grow"></span>
 <input type="search" id="ac-find" aria-label="조건 및 근거 검색" placeholder="ID, 합격 기준, RTL, 시험명 검색">
 ${select('ac-impl',Object.keys(acImpl),'',acImpl,'구현 전체')}
 ${select('ac-result',Object.keys(actions),'',actions,'검증·범위 전체')}
 ${btn('전체 보기','id="ac-reset"','btn')}${btn('CSV ↓','id="ac-export"','action')}</div>
 <div class="ac-cols"><span>요구사항 · 펼쳐서 근거 보기</span><span>구현</span><span>검증 · 세부 충족</span><span>판정 근거와 남은 조건</span></div>
 <div id="ac-body"></div></div></div>`;
 let input=$('ac-find'),imp=$('ac-impl'),filter=$('ac-result');
 function refresh(){
   let v=filter.value;
   let exact=AC.rows.find(r=>r.id.toLowerCase()===input.value.trim().toLowerCase());
   rows=AC.rows.filter(r=>(!focus||r.id===focus)&&(!domain||r.domain===domain)&&
     (!imp.value||r.impl===imp.value)&&(!v||(v==='unmet'?r.verdict!=='pass':
      v==='next'?r.impl==='full'&&r.verdict!=='pass':v==='hardware'?r.impl!=='model':v==='active'?r.impl!=='deferred':r.verdict===v))
      &&(exact?r===exact:hits(acSearch.get(r.id),input.value)));
   document.querySelectorAll('.ac-card').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.domain===domain)));
   $('ac-name').textContent=(domain||'전체')+' 평가 항목';
   $('ac-total').textContent=rows.length+'건';
   $('ac-export').disabled=!rows.length;
   $('ac-body').innerHTML=list(rows.map(acRow))||'<p class="ac-empty">조건에 맞는 항목이 없습니다. 검색어나 필터를 변경해 주세요.</p>';
   let nodes=document.querySelectorAll('.ac-row');
   bookmark(focus?'ac/'+focus:'AC');
   for(let node of nodes){
     node.ontoggle=()=>{
       if(node.open){
         if(!node.lastElementChild.innerHTML)node.lastElementChild.innerHTML=acDetails(acById.get(node.dataset.key));
         bookmark('ac/'+node.dataset.key)
       }else if(!focus)bookmark('AC')
     }
   }
   if(nodes.length===1)nodes[0].open=true
 }
 document.querySelectorAll('.ac-card').forEach(b=>b.onclick=()=>{
    domain=domain===b.dataset.domain&&!focus?'':b.dataset.domain;
    focus='';input.value=imp.value=filter.value='';refresh()
 });
 $('ac-reset').onclick=()=>go('AC');
 $('ac-export').onclick=()=>acExport(rows);
 input.oninput=imp.onchange=filter.onchange=()=>{focus='';refresh()};
 refresh()
}
