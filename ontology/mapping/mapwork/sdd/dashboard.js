// The four requirement levels use a common IP decision, even for shared allocations.
const SD=D.sdd,sdSteps=new Map(SD.steps.map(t=>[t.step_id,t]));
const sdPaths=id=>SD.links[id].map(k=>{
 let b=SD.sub[k],s=SD.soc[b.soc_id],a=SD.ard[s.ard_id];
 return [a.ard_id,s.soc_id,k]
});
const sdNodes={...SD.ard,...SD.soc,...SD.sub};
const sdCond=t=>acById.get(t.criterion_id).children.find(c=>c.id===t.condition_id);
const sdLink=(id,label)=>btn(e(label),`onclick="go('SDD','${id}')"`,'tag');
const sdOps=SD.flows;
const sdScope={stored:'기존 시험',rtl:'RTL 벤치',model:'모델'};
const sdMapByIp=new Map(AC.rows.map(r=>[r.id,[]]));
for(let [candidate,ids] of Object.entries(AC.related))for(let id of ids)sdMapByIp.get(id)?.push(candidate);
const sdMatch=new Map();
for(let r of AC.rows){
 let id=r.id,paths=sdPaths(id),nodes=uniq(paths.flat());
 let fields=[r,sdMapByIp.get(id),SD.work[id],nodes.map(k=>[k,sdNodes[k],SD.base[k],SD.refs[k]]),
   SD.v8.items[id],SD.layouts[id],SD.issues[id],SD.proof[id],SD.steps.filter(t=>t.criterion_id===id)];
 sdMatch.set(id,JSON.stringify(fields).toLowerCase());
}
function sdShortcuts(){
 return `<div class="sd-short line"><b>SDD</b>${sdLink('','ARD → SoC Spec → Subsystem → IP ↗')}
 <span class="grow"></span>${list(Object.entries(sdOps).map(([k,v])=>sdLink(k+'01',v+' ↗')))}</div>`
}
function sdReference(path,r){
 let [a,s]=path;
 let upstream=SD.base[a].map(t=>`<div>${file('ontology/objects.toml:'+t.line_number,t.object_id+' ↗')} · ${e(t.name)}</div>`);
 let source=SD.refs[s].map(t=>{
   let url=t.page?t.source+'#page='+t.page:GIT+t.source+'#L'+t.locator.split('.')[0].slice(1);
   return `<p>${src(url,t.id+' ↗')} ${index2.has(t.id)?btn('후보 매핑',`onclick="go('MAP','',{q:'${t.id}'})"`,'tag'):''}
     <br>${e(t.text)}</p>`
 });
 let local=r.origin?r.citations.map(t=>src(t.url,t.ref+' ↗')).join(' · '):
  r.clause?src(Q.hbf+'#page='+Q.linepg[r.clause],r.source+' ↗'):file(r.source);
 return detail('제품 결정과 원문 보기',`<b>ARD 초안의 근거</b>${list(upstream)}
   <p><b>SoC Spec의 근거</b></p>${list(source)}<b>IP 기준의 출처</b><p>${local}</p>
   문구와 할당은 검토안입니다. 출처 문서는 별도 요구사항 계층으로 세지 않습니다.`)
}
function sdHierarchy(path,r){
 let titles=['ARD · 제품 목표','SoC Spec (Requirement)','Subsystem Requirement','IP Requirement'];
 return `<div class="sd-chain">${list([...path,r.id].map((key,j)=>{
   let node=sdNodes[key],st=SD.stats[key];
   return `<button class="sd-level" ${j===3?`onclick="go('AC','${key}')"`:`data-node="${key}"`}>
   <small>${titles[j]}</small><strong>${e(node?.title||r.title)}</strong>
   <span>${e(key)} ↗</span><div>${e(node?.intent||node?.requirement||r.criterion)}</div>
   <small>${st?`IP 기준 ${st.ip_count} · HW ${st.verified}/${st.hardware_count} 충족${st.model_only?' + 모델 별도':''}`:'개별 합격 기준 및 전체 근거'}</small></button>`
 }))}</div>`
}
function sdEvidence(r,t){
 let id=r.id,proof=(SD.proof[id]||[]).filter(v=>!t||v.condition_id===t.condition_id);
 let cond=t?sdCond(t):null;
 let issues=SD.issues[id]||[];
 let details=proof.map(v=>{
   let path=v.path.startsWith('mapwork/')||v.path.startsWith('generated/')?
     `<code>${e('ontology/mapping/'+v.path)}</code>`:file(v.path);
   let test=v.test_id.startsWith('test/')?file(v.test_id.slice(5)):mono(v.test_id);
   return `<div class="sd-record">${badges(v.outcome,sdScope[v.scope]+' · '+v.outcome)} ${test}
     <div class="tiny">${e(v.condition_id)} · ${e(v.run_id)} · 평가 위치 ${e(v.evaluated_under)}</div>
     ${detail('기록 위치와 실행 조건',`${path}<pre>${e(v.command||'실행 명령 미등록')}</pre>
     <div>입력 ${e(v.inputs||'미등록')}</div>${v.sha256?'SHA-256 '+mono(v.sha256):''}
     ${v.minimum!=null?`<b>측정 ${v.measured} · 하한 ${v.minimum}</b>`:''}`)}</div>`
 }).join('');
 return `<section><h3>검증 근거 <small>${proof.length}개 연결</small></h3>
 ${t?`<div>${acStatus(cond.result)} ${mono(cond.id)}<p>${e(cond.text)}</p><div class="tiny">${e(cond.basis)}</div></div>`:''}
 ${id==='npu/R8'?'<p class="sd-warn">체인 모델 결과입니다. 전체 하드웨어 처리량 검증은 별도로 필요합니다.</p>':proof.some(v=>v.scope==='model')?'<p class="sd-warn">모델 결과입니다. 실물 NAND의 타이밍이나 수명 인증에는 사용할 수 없습니다.</p>':''}
 ${issues.length?list(issues.map(x=>`<div class="sd-warn"><b>${e(x.issue_id)} · IP 판정 차단</b>
    <div>${e(x.condition_id)}</div>해결 확인 시험${JSON.parse(x.required_tests).map(t=>'<div>'+file(t)+'</div>').join('')}</div>`)):''}
 ${details?detail('시험·실행 기록 '+proof.length+'개',details,!!t&&proof.length<=4):'<p class="sd-warn">이 범위에 연결된 유효 실행 기록이 없습니다.</p>'}
 <div class="line sp">${acJump(id,'전체 조건 '+r.children.length+'개와 판정 ↗')}</div></section>`
}
const sdV8Names={required:'재검증 필요',review:'범위 검토',covered:'연결 시험 충족',unchanged:'연결된 변경 없음'};
const sdV8Scope={current:'입력 일치',unversioned:'입력 버전 미확인',stale:'이전 입력',unlinked:'시험 연결 미확정',variant:'다른 시험 형상',scenario:'제한된 실험'};
function sdV8File(repo,path,label=path){
 const name=repo==='knowledge'?'soc_knowledge_space':'Anthropic_concept_to_gds';
 const rev=(SD.v8.changes[repo][path]==='D'?SD.v8.base:SD.v8.revision)[repo];
 const url='https://github.com/happygrowth33-lgtm/'+name+'/blob/'+rev+'/'+path.split('/').map(encodeURIComponent).join('/');
 return `<a href="${e(url)}" target="_blank" rel="noopener noreferrer">${e(label)}</a>`;
}
function sdV8Overview(){
 const counts=Object.fromEntries(Object.keys(sdV8Names).map(k=>[k,AC.rows.filter(r=>SD.v8.items[r.id].state===k).length]));
 const extra=Object.values(SD.v8.items).filter(r=>r.scope==='proposal'&&r.state!=='unchanged').length;
 const list=SD.v8.unmapped.map(([repo,path,why])=>`<div>${sdV8File(repo,path)} · ${e(why)}</div>`).join('');
 return `<div class="sd-v8-bar"><b>V8 · 변경 영향</b>
 ${Object.entries(counts).map(([k,n])=>btn(sdV8Names[k]+' '+n,`data-v8="${k}" aria-pressed="false"`,'tag')).join('')}
 <a href="${SD.knowledge.repository}/blob/main/wiki/V8.md" target="_blank" rel="noopener">위키 제안 검토 ${extra}건</a>
 ${list?`<details><summary>매핑 필요 ${SD.v8.unmapped.length}건</summary>${list}</details>`:''}</div>`;
}
function sdV8Detail(id){
 const {state,changes,results,pending}=SD.v8.items[id];
 const notes={required:'현재 형상에서 관련 시험을 다시 실행하세요.',review:'실행 조건과 연결 범위를 확인하세요.',
 covered:'연결된 시험이 현재 입력에서 통과했습니다. 최종 승인은 별도입니다.',unchanged:'기존 수용 판정과 미해결 사항은 그대로 유지합니다.'};
 const kinds={input:'설계·시험 입력 변경',contract:'사양·배정 변경',evidence:'검증 결과 변경',variant:'실험과 설계의 입력 차이',layout:'물리 설계 변경',missing:'근거 삭제',scenario:'실험 범위 확인',unknown:'조건 연결 확인'};
 const reasons=uniq(changes.map(([repo,path,kind,detail])=>`<p>${e(kinds[kind]||kind)} · ${e(detail||path)}</p>`));
 const tests=results.map(([repo,path,run,c,test,status,valid])=>
    `<p>${mono(status)} · ${e(sdV8Scope[valid])} · ${sdV8File(repo,path,test)} · ${e(run)} / ${e(c)}</p>`).join('');
 const files=changes.map(([repo,path])=>sdV8File(repo,path)).join('<br>');
 return `<section class="sd-v8 ${state}"><b>V8 · ${sdV8Names[state]}</b>
 <div class="tiny">설계 ${e(SD.v8.revision.design.slice(0,8))} · 위키 ${e(SD.v8.revision.knowledge.slice(0,8))}</div>
 ${reasons.join('')}<p>${notes[state]}</p>${tests}
 ${files?`<details><summary>변경 근거</summary>${files}</details>`:''}
 ${pending.length?`<details><summary>현재 결과가 필요한 연결 시험 ${pending.length}건</summary>
 ${pending.map(row=>mono(row.join(' · '))).join('<br>')}</details>`:''}</section>`;
}

function sdKnowledge(id){
 const wiki=SD.knowledge,[area,ard,soc,sub,ip,verification]=wiki.paths[id];
 const root=wiki.repository+'/blob/'+wiki.revision+'/wiki/';
 const ref=(file,label)=>`<a href="${e(root+file)}" target="_blank" rel="noopener noreferrer">${e(label)}</a>`;
 const paired=new URLSearchParams(location.search).get('paired')==='1';
 const dashboard=paired?`<a class="sd-peer" href="../../../soc_knowledge_space/index.html?paired=1#sdd/${e(id)}">통합 대시보드 열기</a>`:'';
 return `<section class="sd-knowledge"><div class="line"><b class="grow">SoC Knowledge Space</b>
   ${ref('SDD.md','전체 현황')}${dashboard}</div>
   <div class="line">${[ard,soc,sub,ip].map(k=>ref('trace/'+k+'.md',k)).join(' → ')}</div>
   <div class="line">${ref('sdd/'+area+'.md#'+ip.toLowerCase(),'요구사항과 근거')}
     ${ref('trace/'+verification+'.md','검증 기록')}
     <span class="tiny">위키 검토본 ${e(wiki.revision.slice(0,8))} · 공통 ID ${mono(id)}</span></div></section>`;
}

function sdReview(id,t,path){
 let r=acById.get(id),w=SD.work[id],b=SD.sub[path[2]],layouts=SD.layouts[id]||[];
 let anchors=[...r.anchors];
 if(t?.control_path)anchors.unshift([t.control_path,t.line_number,t.excerpt]);
 let links=anchors.map(([f,n,line])=>`<div class="sd-ref">${file(f+':'+n)}
   ${btn('영향 조회',`data-impact="${e(f)}"`,'tag')}<pre>${e(line)}</pre></div>`);
 let places=uniq(layouts.map(x=>`<div class="sd-record">${file('docs/layout_state.md:'+x.line_number,x.block+' ↗')} · <b>${e(x.stage)}</b> · ${x.relation==='block'?'해당 블록':'상위 블록'}
    <div class="tiny">${e(x.run_name)} · ${e(x.violations||'위반 정보 없음')}</div></div>`));
 let also=SD.steps.filter(v=>v.criterion_id===id&&v!==t);
 return `<div class="sd-topline"><div class="line"><h2 class="grow">${t?e(t.step_id+' · '+t.stage):e(r.title)}</h2>
    ${t?'선택 조건 '+acStatus(sdCond(t).result):''}</div>
    ${t?`<p>${e(t.check_text)}</p>`:''}
    <div class="line">IP ${mono(id)} ${badges('blue',acImpl[r.impl])} ${acStatus(r.verdict)}
    ${r.origin?badges('muted',AC.extra.origin[r.origin]):''}${badges('muted','승인 미연동')}</div>
    ${SD.links[id].length>1?`<div class="line sp">할당 경로 ${list(SD.links[id].map((k,i)=>btn((i?'공유 · ':'주관 · ')+e(SD.sub[k].title),`data-via="${k}" aria-pressed="${k===path[2]}"`,'tag')))}</div>`:''}</div>
   ${sdV8Detail(id)}
   ${sdKnowledge(id)}
   ${kbRefs(id)}
   ${sdHierarchy(path,r)}
   ${sdReference(path,r)}
   <section class="sd-plan"><h3>후속 업무 제안 · ${e(w.activity)}</h3>
    <p>${e(w.next_action)}</p><div class="tiny">담당 · ${e(w.proposed_owner)} 검토 제안 &nbsp; ｜ &nbsp; 할당 대상 · ${e(b.planned_target)}</div>
   </section>
   <div class="sd-work"><div><section><h3>구현과 설계 근거</h3><p>${e(r.observation)}</p>
     ${links.length?detail('RTL·펌웨어·자료 '+links.length+'곳',list(links),!!t):'<p class="tiny">검토한 구현 위치가 없습니다.</p>'}</section>
     <section><h3>배치·배선 <small>PnR</small></h3>${places.length?list(places):'<p class="tiny">이 IP에 연결된 블록 기록이 없습니다.</p>'}
     <p class="tiny">ASAP7 예측 공정의 블록별 기록입니다. 제품 승인과 분리합니다.</p></section></div>
    <div><section><h3>검증 계획</h3><p>${e(w.verification_plan)}</p>
    <div class="tiny">IP 판정 사유 · ${e(r.why)}</div></section>${sdEvidence(r,t)}</div></div>
   ${also.length?`<div class="tags sp">같은 IP의 다른 확인 지점 ${list(also.map(v=>sdLink(v.step_id,v.step_id+' '+v.stage)))}</div>`:''}`
}
function sdInputs(){
 return detail('개발 입력과 적용 범위',list(SD.inputs.map(x=>`<div class="sd-input">
 <strong>${e(x.input_name)}</strong><span>${e(x.note)} ${file(x.locator,'근거 ↗')}</span></div>`))+
 '<div class="tiny">각 ARD는 제품 목표와 설계 결정에서 도출한 초안입니다. 정식 승인과 Jira·Jenkins 연동은 별도입니다.</div>')
}
function sdView(){
 let step=sdSteps.get(cur),mode=step?.step_id[0]||'',focus=cur in sdNodes?cur:'';
 let active=step?.step_id||(acById.has(cur)?cur:'need/read_sizes'),via='',rows=[],impact='';
 let names=Object.fromEntries(Object.entries(sdNodes).map(([k,v])=>[k,v.title]));
 let nodeSelect=(id,keys,caption)=>select(id,keys,'',names,caption);
 let ops=Object.entries(sdOps).map(([key,op])=>{
   let steps=SD.steps.filter(t=>t.operation===op);
   return btn(e(op)+' <small>'+steps.length+'</small>',`data-op="${key}"`,'sd-mode')
 });
 $('app').innerHTML=`<div id="sd">
   <div class="sd-header"><b>SDD 요구사항 추적</b>
   <span>ARD ${Object.keys(SD.ard).length} · SoC ${Object.keys(SD.soc).length} · Subsystem ${Object.keys(SD.sub).length} · IP 요구사항 ${AC.rows.length}</span>
   <span class="grow"></span>${btn('목록 CSV ↓','id="sd-csv"','action')}</div>
   <div class="sd-tabs">${btn('전체 계층','data-op=""','sd-mode')}${list(ops)}</div>
   <div class="sd-intro"><div id="sd-info"></div>${sdInputs()}</div>
   ${sdV8Overview()}
   <div class="sd-tools ac-tools"><input type="search" id="sd-q" aria-label="SDD 검색" placeholder="ID, 블록, RTL, 시험, 결함 검색">
    <div id="sd-filters">${nodeSelect('sd-ard',Object.keys(SD.ard),'ARD 전체')}
    ${nodeSelect('sd-soc',Object.keys(SD.soc),'SoC Spec 전체')}
    ${nodeSelect('sd-sub',Object.keys(SD.sub),'Subsystem 전체')}</div>
    ${select('sd-task',uniq(Object.values(SD.work).map(t=>t.activity)),'',{},'후속 업무 전체')}
    ${btn('초기화','id="sd-clear"','btn')}</div>
   <div id="sd-impact"></div>
   <div class="sd-grid"><aside><div id="sd-count"></div><div id="sd-list"></div></aside>
    <article id="sd-panel"></article></div>
   <p class="tiny">설계 기준 ${e(D.sha.slice(0,7))} · 사양과 요구사항은 SoC에서 한 항목으로 관리합니다. ARD와 할당은 저장소 기반 검토안입니다. 외부 업무 생성과 최종 승인은 연동되지 않았습니다.</p></div>`;
 let v8filter='';
 let ard=$('sd-ard'),soc=$('sd-soc'),sub=$('sd-sub'),q=$('sd-q'),task=$('sd-task');
 function choices(el,keys,title){
   el.replaceChildren(new Option(title,''),...keys.map(k=>new Option(names[k],k)))
 }
 function cascade(k){
   let b=SD.sub[k],s=SD.soc[b?.soc_id||k];
   ard.value=s?.ard_id||(SD.ard[k]?k:'');
   let skeys=Object.keys(SD.soc).filter(x=>!ard.value||SD.soc[x].ard_id===ard.value);
   choices(soc,skeys,'SoC Spec 전체');
   soc.value=s?.soc_id||'';
   let bkeys=Object.keys(SD.sub).filter(x=>soc.value?SD.sub[x].soc_id===soc.value:skeys.includes(SD.sub[x].soc_id));
   choices(sub,bkeys,'Subsystem 전체');
   sub.value=b?.subsystem_id||''
 }
 function preferred(ip,t){
   let paths=sdPaths(ip);
   return paths.find(x=>x.includes(via))||paths.find(x=>x.includes(sub.value||soc.value||ard.value))||
     paths.find(x=>x.includes(t?.subsystem_id))||paths[0]
 }
 function showRow(key,scroll=false){
   let item=rows.find(v=>v.key===key);
   active=item?.key||'';
   for(let b of $('sd-list').children)b.setAttribute('aria-pressed',String(b.dataset.row===active));
   $('sd-panel').innerHTML=item?sdReview(item.id,item.t,preferred(item.id,item.t)):'<p>일치하는 항목이 없습니다. 검색이나 필터를 조정하세요.</p>';
   bookmark('sdd/'+(active||''));
   if(scroll&&matchMedia('(max-width:850px)').matches)$('sd-panel').scrollIntoView({block:'start'})
 }
 function refresh(){
   let filter=sub.value||soc.value||ard.value;
   let term=q.value.trim(),exact=sdSteps.get(term.toUpperCase());
   for(const b of $('sd').querySelectorAll('[data-v8]'))b.setAttribute('aria-pressed',String(b.dataset.v8===v8filter));
   let matches=id=>(!v8filter||SD.v8.items[id].state===v8filter)&&(!task.value||SD.work[id].activity===task.value)&&
     (!impact||acById.get(id).anchors.some(a=>a[0]===impact)||SD.steps.some(t=>t.control_path===impact&&t.criterion_id===id))&&
     (!term||(exact?exact.criterion_id===id:acById.has(term)?term===id:hits(sdMatch.get(id),term)))&&(!filter||sdPaths(id).some(v=>v.includes(filter)));
   rows=mode?SD.steps.filter(t=>t.step_id[0]===mode&&(!exact||t===exact)&&matches(t.criterion_id)).map(t=>({key:t.step_id,id:t.criterion_id,t})):
    AC.rows.filter(r=>matches(r.id)).map(r=>({key:r.id,id:r.id}));
   $('sd-filters').hidden=!!mode;
   $('sd-impact').innerHTML=impact?`<div class="sd-warn">${mono(impact)} 변경 시 검토할 연결 항목 · 직접 참조한 위치 기준</div>`:'';
   for(let b of document.querySelectorAll('.sd-mode'))b.setAttribute('aria-pressed',String(b.dataset.op===mode));
   $('sd-info').textContent=mode?'숫자는 확인 지점 수입니다. 정상·예외 조건을 포함하며 여러 벤치의 기록을 사용합니다.':
     '각 계층을 선택하면 관련 IP 요구사항이 보입니다. 하드웨어 검증 수치에서 공통 항목은 한 번씩 셉니다.';
   $('sd-count').textContent=(mode?sdOps[mode]+' 확인 지점':'IP 요구사항')+' · '+rows.length+'건';
   $('sd-list').innerHTML=list(rows.map(({key,id,t})=>{
     let r=acById.get(id);
     return `<button data-row="${e(key)}"><span><small>${e(key)}</small>${e(t?.stage||r.title)}</span>${acStatus(t?sdCond(t).result:r.verdict)}</button>`
   }));
   showRow(rows.find(x=>x.key===active)?.key||rows[0]?.key);
   let selected=$('sd-list').querySelector('[aria-pressed=true]');
   if(selected)$('sd-list').scrollTop=selected.offsetTop-$('sd-list').clientHeight/3;
 }
 function reset(k=''){
   q.value=task.value=via=impact=v8filter='';cascade(k);
 }
 $('sd').onclick=evt=>{
   let b=evt.target.closest('button');
   if(!b)return;
   let d=b.dataset;
   if(d.v8){
     const next=v8filter===d.v8?'':d.v8;
     mode='';reset();v8filter=next;refresh()
   }else if(d.op!==undefined){
     mode=d.op;active=mode?mode+'01':'need/read_sizes';reset();refresh()
   }else if(d.row){via='';showRow(d.row,true)}
   else if(d.via){via=d.via;showRow(active)}
   else if(d.node){
     active=sdSteps.get(active)?.criterion_id||active;mode='';reset(d.node);refresh()
   }else if(d.impact){
     active=sdSteps.get(active)?.criterion_id||active;mode='';reset();impact=d.impact;refresh()
   }
 };
 q.oninput=()=>{via='';refresh()};
 task.onchange=()=>{via='';refresh()};
 for(let el of [ard,soc,sub])el.onchange=()=>{
   via='';cascade(el.value||(el===sub?soc.value:el===soc?ard.value:''));refresh()
 };
 $('sd-clear').onclick=()=>go('SDD');
 $('sd-csv').onclick=()=>{
   let data=[['ARD','제품 목표 초안','SoC','SoC Spec (Requirement)','Subsystem','Subsystem Requirement','IP','IP Requirement','할당','담당 제안','확인 지점','확인 내용','조건 ID','조건 판정','구현','IP 검증','검증 계획','후속 업무 제안','승인','커밋','V8 재검증','결과 연결 수']];
   for(let {id,t} of rows){
     let r=acById.get(id),[a,s,b]=preferred(id,t),w=SD.work[id];
     data.push([a,SD.ard[a].intent,s,SD.soc[s].requirement,b,SD.sub[b].requirement,id,r.criterion,
       SD.links[id][0]===b?'주관':'공유',w.proposed_owner,t?.step_id,t?.check_text,t?.condition_id,
       t?AC.states[sdCond(t).result]:'',acImpl[r.impl],AC.states[r.verdict],w.verification_plan,w.next_action,'',D.sha,sdV8Names[SD.v8.items[id].state],SD.v8.items[id].results.length])
   }
   let cell=x=>'"'+String(x??'').replace(/^[=+\-@\t\r]/,"'$&").replaceAll('"','""')+'"';
   let a=document.createElement('a');
   a.download='sdd-'+(mode?sdOps[mode].replace(' ','-'):'IP')+'-'+rows.length+'.csv';
   a.href=URL.createObjectURL(new Blob(['\uFEFF'+data.map(line=>line.map(cell).join(',')).join('\r\n')],{type:'text/csv;charset=utf-8'}));
   a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1500)
 };
 cascade(focus);refresh()
}
