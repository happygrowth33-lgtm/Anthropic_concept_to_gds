// The four requirement levels use a common IP decision, even for shared allocations.
// Keep the reviewed evidence, verdicts and identifiers intact. Translate presentation fields only.
const sdText=value=>D.sdd.english[value]??value;
const sdFields=(item,keys)=>({...item,...Object.fromEntries(keys.map(k=>[k,sdText(item[k])]))});
const sdGroup=(group,keys)=>Object.fromEntries(Object.entries(group).map(([id,r])=>[id,sdFields(r,keys)]));
const SD={...D.sdd,
 ard:sdGroup(D.sdd.ard,['title','intent']),
 soc:sdGroup(D.sdd.soc,['title','requirement']),
 sub:sdGroup(D.sdd.sub,['title','requirement','planned_target']),
 work:sdGroup(D.sdd.work,['activity','next_action','verification_plan','proposed_owner']),
 inputs:D.sdd.inputs.map(r=>sdFields(r,['note'])),
 steps:D.sdd.steps.map(r=>sdFields(r,['stage','check_text']))
};
const sdSync=syncView(SD.sync);
const sdPlanning=makePlanning(SD.planning.data,SD.knowledge.repository+'/blob/'+SD.planning.revision+'/wiki/',
    id=>SD.v8.items[id]?.state,true);
const sdSteps=new Map(SD.steps.map(t=>[t.step_id,t]));
const sdRows=AC.rows.map(r=>({...sdFields(r,['title','criterion','observation','why']),
 children:r.children.map(c=>sdFields(c,['text','basis']))}));
const sdById=new Map(sdRows.map(r=>[r.id,r]));
const sdImpl={full:'Implemented',partial:'Partially implemented',deferred:'Deferred',absent:'Unimplemented',unknown:'Unknown',model:'Model only'};
const sdStates={older:'Inputs changed','no result':'No result','no test':'No test',weak:'Evidence gap',failed:'Failed',
 blocked:'Blocked',gap:'Required checks incomplete',pass:'Passed',deferred:'Deferred',missing:'Missing result',stale:'Input mismatch'};
const sdStatus=s=>badges(({pass:'pass',blocked:'failed',failed:'failed',deferred:'muted'})[s]||'gap',sdStates[s]||s);
const sdOrigins={spec:'HBF specification',design:'Internal design',proposal:'Proposal'};
const sdNav={DEV:'SoC status',FW:'Firmware',REG:'Registers and ABI',AC:'Acceptance',SDD:'SDD requirements',MAP:'Mapping',TOPIC:'Review topics',
 HBF:'HBF spec',NPU:'NPU design',UC:'UCIe candidates',INV:'Candidate review',RULE:'Checks',GOAL:'System goals',PKG:'Package tests',OPS:'Change review',ALL:'Search all'};
const sdShell=[
 ['title','SoC design trace · HBF / NPU / UCIe'],['header .brand','SoC / Design trace'],
 ['header #commit','Design @ '+D.sha.slice(0,7)],['header .wide','Read-only GitHub snapshot'],['main .top h1','From specification to verification'],
 ['main .top .pill','Approval tracking offline'],['main .top button','Change review examples ↗'],
 ['footer','Read-only snapshot. File links point to pinned commits. Private sources require GitHub access. Product approval and shipment readiness are assessed separately.']
].map(([selector,title])=>{let el=document.querySelector(selector);return [el,title,el.textContent]});
function sdChrome(active){
 document.documentElement.lang=active?'en':'ko';
 for(const [el,title,original] of sdShell)el.textContent=active?title:original;
 return active?sdNav:names
}
function sdFirmware(id){
 const links=KB.links.filter(x=>x.ip_id===id).map(x=>kbAction('FW',x.guide,sdText(kbGuide(x.guide).title)));
 const regs=KB.regs.filter(x=>x.ip_id===id);
 if(regs.length)links.push(btn('Related registers and fields · '+regs.length+' ↗',`onclick="kbIpRegs('${id}','${regs[0].symbol}')"`,'tag'));
 return links.length?`<div class="kb-back">Firmware references (Korean) &nbsp;${links.join(' ')}</div>`:''
}
const sdPaths=id=>SD.links[id].map(k=>{
 let b=SD.sub[k],s=SD.soc[b.soc_id],a=SD.ard[s.ard_id];
 return [a.ard_id,s.soc_id,k]
});
const sdNodes={...SD.ard,...SD.soc,...SD.sub};
const sdCond=t=>sdById.get(t.criterion_id).children.find(c=>c.id===t.condition_id);
const sdLink=(id,label)=>btn(e(label),`onclick="go('SDD','${id}')"`,'tag');
const sdOps=SD.flows;
const sdScope={stored:'Stored test',rtl:'RTL bench',model:'Model'};
const sdMapByIp=new Map(sdRows.map(r=>[r.id,[]]));
for(let [candidate,ids] of Object.entries(AC.related))for(let id of ids)sdMapByIp.get(id)?.push(candidate);
const sdMatch=new Map();
for(let r of sdRows){
 let id=r.id,paths=sdPaths(id),nodes=uniq(paths.flat());
 let fields=[r,acById.get(id),sdMapByIp.get(id),SD.work[id],nodes.map(k=>[k,sdNodes[k],SD.base[k],SD.refs[k]]),
   SD.v8.items[id],SD.layouts[id],SD.issues[id],SD.proof[id],SD.steps.filter(t=>t.criterion_id===id)];
 sdMatch.set(id,JSON.stringify(fields).toLowerCase()+' '+sdPlanning.search(id));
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
   return `<p>${src(url,t.id+' ↗')} ${index2.has(t.id)?btn('Candidate mapping (Korean)',`onclick="go('MAP','',{q:'${t.id}'})"`,'tag'):''}
     <br>${e(sdText(t.text))}</p>`
 });
 let local=r.origin?r.citations.map(t=>src(t.url,t.ref+' ↗')).join(' · '):
  r.clause?src(Q.hbf+'#page='+Q.linepg[r.clause],r.source+' ↗'):file(r.source);
 return detail('Product decisions and source references',`<b>Draft ARD sources</b>${list(upstream)}
   <p><b>SoC specification sources</b></p>${list(source)}<b>IP criterion source</b><p>${local}</p>
   Wording and allocation are under review. Source documents do not add another requirement level.`)
}
function sdHierarchy(path,r){
 let titles=['ARD · Product objective','SoC Spec (Requirement)','Subsystem Requirement','IP Requirement'];
 return `<div class="sd-chain">${list([...path,r.id].map((key,j)=>{
   let node=sdNodes[key],st=SD.stats[key];
   return `<button class="sd-level" ${j===3?`onclick="go('AC','${key}')"`:`data-node="${key}"`}>
   <small>${titles[j]}</small><strong>${e(node?.title||r.title)}</strong>
   <span>${e(key)} ↗</span><div>${e(node?.intent||node?.requirement||r.criterion)}</div>
   <small>${st?`IP requirements · ${st.ip_count} · Hardware verified · ${st.verified}/${st.hardware_count}${st.model_only?' · Models separate':''}`:'Criteria and full evidence (Korean)'}</small></button>`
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
     <div class="tiny">${e(v.condition_id)} · ${e(v.run_id)} · Evaluated under ${e(v.evaluated_under)}</div>
     ${detail('Source and run configuration',`${path}<pre>${e(v.command||'No command recorded')}</pre>
     <div>Inputs · ${e(v.inputs||'Unrecorded')}</div>${v.sha256?'SHA-256 '+mono(v.sha256):''}
     ${v.minimum!=null?`<b>Measured ${v.measured} · Minimum ${v.minimum}</b>`:''}`)}</div>`
 }).join('');
 return `<section><h3>Verification evidence <small>${proof.length} linked</small></h3>
 ${t?`<div>${sdStatus(cond.result)} ${mono(cond.id)}<p>${e(cond.text)}</p><div class="tiny">${e(cond.basis)}</div></div>`:''}
 ${id==='npu/R8'?'<p class="sd-warn">Chain model results. Full hardware throughput requires separate verification.</p>':proof.some(v=>v.scope==='model')?'<p class="sd-warn">Model results. Physical NAND timing and endurance require separate qualification.</p>':''}
 ${issues.length?list(issues.map(x=>`<div class="sd-warn"><b>${e(x.issue_id)} · IP verification blocked</b>
    <div>${e(x.condition_id)}</div>Tests required to close the issue${JSON.parse(x.required_tests).map(t=>'<div>'+file(t)+'</div>').join('')}</div>`)):''}
 ${details?detail('Tests and runs · '+proof.length,details,!!t&&proof.length<=4):'<p class="sd-warn">No valid run records are linked to this scope.</p>'}
 <div class="line sp">${acJump(id,'All '+r.children.length+' criteria and decisions (Korean) ↗')}</div></section>`
}
const sdV8Names={required:'Retest required',review:'Review scope',covered:'Linked tests passed',unchanged:'No linked changes'};
const sdV8Scope={current:'Inputs match',unversioned:'Input version unknown',stale:'Inputs changed',unlinked:'Test link unconfirmed',variant:'Different configuration',scenario:'Limited scenario'};
function sdV8File(repo,path,label=path){
 const name=repo==='knowledge'?'soc_knowledge_space':'Anthropic_concept_to_gds';
 const rev=(SD.v8.changes[repo][path]==='D'?SD.v8.base:SD.v8.revision)[repo];
 const url='https://github.com/happygrowth33-lgtm/'+name+'/blob/'+rev+'/'+path.split('/').map(encodeURIComponent).join('/');
 return `<a href="${e(url)}" target="_blank" rel="noopener noreferrer">${e(label)}</a>`;
}
function sdV8Overview(){
 const counts=Object.fromEntries(Object.keys(sdV8Names).map(k=>[k,sdRows.filter(r=>SD.v8.items[r.id].state===k).length]));
 const extra=Object.values(SD.v8.items).filter(r=>r.scope==='proposal'&&r.state!=='unchanged').length;
 const list=SD.v8.unmapped.map(([repo,path,why])=>`<div>${sdV8File(repo,path)} · ${e(why)}</div>`).join('');
 return `<div class="sd-v8-bar"><b>V8 · Change impact</b>
 ${Object.entries(counts).map(([k,n])=>btn(sdV8Names[k]+' '+n,`data-v8="${k}" aria-pressed="false"`,'tag')).join('')}
 <a href="${SD.knowledge.repository}/blob/main/wiki/V8.md" target="_blank" rel="noopener">Wiki proposals to review · ${extra}</a>
 ${list?`<details><summary>Changes to map · ${SD.v8.unmapped.length}</summary>${list}</details>`:''}</div>`;
}
function sdV8Detail(id){
 const {state,changes,results,pending}=SD.v8.items[id];
 const notes={required:'Rerun the affected tests on the current configuration.',review:'Review the run configuration and test coverage.',
 covered:'Linked tests passed with the current inputs. Assess final approval separately.',unchanged:'Keep the existing acceptance decision and open issues.'};
 const kinds={input:'Design or test input changed',contract:'Specification or allocation changed',evidence:'Verification results changed',variant:'Experiment inputs differ from design',layout:'Physical design changed',missing:'Evidence removed',scenario:'Review experiment scope',unknown:'Check criterion links'};
 const reasons=uniq(changes.map(([repo,path,kind,detail])=>`<p>${e(kinds[kind]||kind)} · ${e(detail||path)}</p>`));
 const tests=results.map(([repo,path,run,c,test,status,valid])=>
    `<p>${mono(status)} · ${e(sdV8Scope[valid])} · ${sdV8File(repo,path,test)} · ${e(run)} / ${e(c)}</p>`).join('');
 const files=changes.map(([repo,path])=>sdV8File(repo,path)).join('<br>');
 return `<section class="sd-v8 ${state}"><b>V8 · ${sdV8Names[state]}</b>
 <div class="tiny">Design ${e(SD.v8.revision.design.slice(0,8))} · Knowledge ${e(SD.v8.revision.knowledge.slice(0,8))}</div>
 ${reasons.join('')}<p>${notes[state]}</p>${tests}
 ${files?`<details><summary>Changed files</summary>${files}</details>`:''}
 ${pending.length?`<details><summary>Tests awaiting current results · ${pending.length}</summary>
 ${pending.map(row=>mono(row.join(' · '))).join('<br>')}</details>`:''}</section>`;
}

function sdKnowledge(id){
 const wiki=SD.knowledge,[area,ard,soc,sub,ip,verification]=wiki.paths[id];
 const root=wiki.repository+'/blob/'+wiki.revision+'/wiki/';
 const ref=(file,label)=>`<a href="${e(root+file)}" target="_blank" rel="noopener noreferrer">${e(label)}</a>`;
 const paired=new URLSearchParams(location.search).get('paired')==='1';
 const dashboard=paired?`<a class="sd-peer" href="../../../soc_knowledge_space/index.html?paired=1#sdd/${e(id)}">Open dashboard</a>`:'';
 return `<section class="sd-knowledge"><div class="line"><b class="grow">SoC Knowledge Space</b>
   ${ref('SDD.md','Overview')}${dashboard}</div>
   <div class="line">${[ard,soc,sub,ip].map(k=>ref('trace/'+k+'.md',k)).join(' → ')}</div>
   <div class="line">${ref('sdd/'+area+'.md#'+ip.toLowerCase(),'Requirements and evidence')}
     ${ref('trace/'+verification+'.md','Verification record')}
     <span class="tiny">Wiki revision ${e(wiki.revision.slice(0,8))} · Shared ID ${mono(id)}</span></div></section>`;
}

function sdReview(id,t,path){
 let r=sdById.get(id),w=SD.work[id],b=SD.sub[path[2]],layouts=SD.layouts[id]||[];
 let anchors=[...r.anchors];
 if(t?.control_path)anchors.unshift([t.control_path,t.line_number,t.excerpt]);
 let links=anchors.map(([f,n,line])=>`<div class="sd-ref">${file(f+':'+n)}
   ${btn('Show impact',`data-impact="${e(f)}"`,'tag')}<pre>${e(line)}</pre></div>`);
 let places=uniq(layouts.map(x=>`<div class="sd-record">${file('docs/layout_state.md:'+x.line_number,x.block+' ↗')} · <b>${e(x.stage)}</b> · ${x.relation==='block'?'Direct block':'Parent block'}
    <div class="tiny">${e(x.run_name)} · ${e(x.violations||'No violation data')}</div></div>`));
 let also=SD.steps.filter(v=>v.criterion_id===id&&v!==t);
 return `<div class="sd-topline"><div class="line"><h2 class="grow">${t?e(t.step_id+' · '+t.stage):e(r.title)}</h2>
    ${t?'Selected criterion '+sdStatus(sdCond(t).result):''}</div>
    ${t?`<p>${e(t.check_text)}</p>`:''}
    <div class="line">IP ${mono(id)} ${badges('blue',sdImpl[r.impl])} ${sdStatus(r.verdict)}
    ${r.origin?badges('muted',sdOrigins[r.origin]):''}${badges('muted','Approval not linked')}</div>
    ${SD.links[id].length>1?`<div class="line sp">Allocation ${list(SD.links[id].map((k,i)=>btn((i?'Shared · ':'Primary · ')+e(SD.sub[k].title),`data-via="${k}" aria-pressed="${k===path[2]}"`,'tag')))}</div>`:''}</div>
   <p><a href="physical.html#req/${e(id)}">Physical design &amp; PPA for ${e(id)} ↗</a></p>
   ${sdPlanning.trace(id)}
   ${sdSync.detail(id)}
   ${sdV8Detail(id)}
   ${sdKnowledge(id)}
   ${sdFirmware(id)}
   ${sdHierarchy(path,r)}
   ${sdReference(path,r)}
   <section class="sd-plan"><h3>Suggested next step · ${e(w.activity)}</h3>
    <p>${e(w.next_action)}</p><div class="tiny">Proposed owner · ${e(w.proposed_owner)} &nbsp; | &nbsp; Target · ${e(b.planned_target)}</div>
   </section>
   <div class="sd-work"><div><section><h3>Implementation and design evidence</h3><p>${e(r.observation)}</p>
     ${links.length?detail('RTL, firmware and references · '+links.length,list(links),!!t):'<p class="tiny">No implementation locations have been reviewed.</p>'}</section>
     <section><h3>Place and route <small>PnR</small></h3>${places.length?list(places):'<p class="tiny">No block records are linked to this IP.</p>'}
     <p class="tiny">These block results use the ASAP7 predictive process. Product qualification is separate.</p></section></div>
    <div><section><h3>Verification plan</h3><p>${e(w.verification_plan)}</p>
    <div class="tiny">Decision basis · ${e(r.why)}</div></section>${sdEvidence(r,t)}</div></div>
   ${also.length?`<div class="tags sp">Other checks for this IP ${list(also.map(v=>sdLink(v.step_id,v.step_id+' '+v.stage)))}</div>`:''}`
}
function sdInputs(){
 return detail('Development inputs and scope',list(SD.inputs.map(x=>`<div class="sd-input">
 <strong>${e(x.input_name)}</strong><span>${e(x.note)} ${file(x.locator,'Source ↗')}</span></div>`))+
 '<div class="tiny">Each draft ARD reflects product goals and design decisions. Formal approval and Jira or Jenkins integration remain separate.</div>')
}
function sdReveal(){
 const items=$('sd-list'),selected=items?.querySelector('[aria-pressed=true]');
 if(selected)items.scrollTop=selected.offsetTop-Math.min(items.clientHeight/3,150)
}
window.addEventListener('resize',sdReveal);
function sdView(){
 const initialPlan=Object.hasOwn(SD.planning.data.plans,cur)?cur:'';
 const firstMember=initialPlan?SD.planning.data.plans[initialPlan].members.find(k=>sdById.has(k)):null;
 let step=sdSteps.get(cur),mode=step?.step_id[0]||'',focus=cur in sdNodes?cur:'';
 let active=firstMember||step?.step_id||(sdById.has(cur)?cur:'need/read_sizes'),via='',rows=[],impact='';
 let names=Object.fromEntries(Object.entries(sdNodes).map(([k,v])=>[k,v.title]));
 let nodeSelect=(id,keys,caption)=>select(id,keys,'',names,caption);
 let ops=Object.entries(sdOps).map(([key,op])=>{
   let steps=SD.steps.filter(t=>t.operation===op);
   return btn(e(op)+' <small>'+steps.length+'</small>',`data-op="${key}"`,'sd-mode')
 });
 $('app').innerHTML=`<div id="sd">
   <div class="sd-header"><b>SDD requirement tracker</b>
   <span>ARD ${Object.keys(SD.ard).length} · SoC ${Object.keys(SD.soc).length} · Subsystem ${Object.keys(SD.sub).length} · IP requirements ${sdRows.length}</span>
   <span class="grow"></span><a href="physical.html">V10.1 · Physical design &amp; PPA</a>${btn('Export CSV ↓','id="sd-csv"','action')}</div>
   ${sdSync.overview()}
   <div class="sd-tabs">${btn('All levels','data-op=""','sd-mode')}${list(ops)}</div>
   <div class="sd-intro"><div id="sd-info"></div>${sdInputs()}</div>
   ${sdV8Overview()}
   ${sdPlanning.picker()}
   <p class="tiny">Planning snapshot · ${e(SD.planning.revision.slice(0,10))} · Proposed IPs open in the wiki and are excluded from design totals.</p>
   <div class="sd-tools ac-tools"><input type="search" id="sd-q" aria-label="Search requirements" placeholder="Search ID, RTL, test or issue">
    <div id="sd-filters">${nodeSelect('sd-ard',Object.keys(SD.ard),'All ARDs')}
    ${nodeSelect('sd-soc',Object.keys(SD.soc),'All SoC specs')}
    ${nodeSelect('sd-sub',Object.keys(SD.sub),'All subsystems')}</div>
    ${select('sd-task',uniq(Object.values(SD.work).map(t=>t.activity)),'',{},'All next steps')}
    ${btn('Reset','id="sd-clear"','btn')}</div>
   <div id="sd-impact"></div>
   <div class="sd-grid"><aside><div id="sd-count"></div><div id="sd-list"></div></aside>
    <article id="sd-panel"></article></div>
   <p class="tiny">Design baseline ${e(D.sha.slice(0,7))} · Each SoC specification entry represents one requirement. ARDs and allocations are drafts. External task creation and final approval are offline.</p></div>`;
 let v8filter='';
 let ard=$('sd-ard'),soc=$('sd-soc'),sub=$('sd-sub'),q=$('sd-q'),task=$('sd-task');
 function choices(el,keys,title){
   el.replaceChildren(new Option(title,''),...keys.map(k=>new Option(names[k],k)))
 }
 function cascade(k){
   let b=SD.sub[k],s=SD.soc[b?.soc_id||k];
   ard.value=s?.ard_id||(SD.ard[k]?k:'');
   let skeys=Object.keys(SD.soc).filter(x=>!ard.value||SD.soc[x].ard_id===ard.value);
   choices(soc,skeys,'All SoC specs');
   soc.value=s?.soc_id||'';
   let bkeys=Object.keys(SD.sub).filter(x=>soc.value?SD.sub[x].soc_id===soc.value:skeys.includes(SD.sub[x].soc_id));
   choices(sub,bkeys,'All subsystems');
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
   $('sd-panel').innerHTML=item?sdReview(item.id,item.t,preferred(item.id,item.t)):'<p>No matches. Try another search or filter.</p>';
   bookmark('sdd/'+(active||''));
   if(scroll&&matchMedia('(max-width:850px)').matches)$('sd-panel').scrollIntoView({block:'start'})
 }
 function refresh(){
   let filter=sub.value||soc.value||ard.value;
   let term=q.value.trim(),exact=sdSteps.get(term.toUpperCase());
   for(const b of $('sd').querySelectorAll('[data-v8]'))b.setAttribute('aria-pressed',String(b.dataset.v8===v8filter));
   let matches=id=>(!v8filter||SD.v8.items[id].state===v8filter)&&(!task.value||SD.work[id].activity===task.value)&&
     (!impact||sdById.get(id).anchors.some(a=>a[0]===impact)||SD.steps.some(t=>t.control_path===impact&&t.criterion_id===id))&&
     (!term||(exact?exact.criterion_id===id:sdById.has(term)?term===id:hits(sdMatch.get(id),term)))&&(!filter||sdPaths(id).some(v=>v.includes(filter)));
   rows=mode?SD.steps.filter(t=>t.step_id[0]===mode&&(!exact||t===exact)&&matches(t.criterion_id)).map(t=>({key:t.step_id,id:t.criterion_id,t})):
    sdRows.filter(r=>matches(r.id)).map(r=>({key:r.id,id:r.id}));
   $('sd-filters').hidden=!!mode;
   $('sd-impact').innerHTML=impact?`<div class="sd-warn">${mono(impact)} · Review these direct references when this file changes.</div>`:'';
   for(let b of document.querySelectorAll('.sd-mode'))b.setAttribute('aria-pressed',String(b.dataset.op===mode));
   $('sd-info').textContent=mode?'Counts include normal and exceptional cases across multiple test benches.':
     'Select a level to see its IP requirements. Hardware verification counts each shared requirement once.';
   $('sd-count').textContent=(mode?sdOps[mode]+' checks':'IP requirements')+' · '+rows.length;
   $('sd-list').innerHTML=list(rows.map(({key,id,t})=>{
     let r=sdById.get(id);
     return `<button data-row="${e(key)}"><span><small>${e(key)}</small>${e(t?.stage||r.title)}</span>${sdStatus(t?sdCond(t).result:r.verdict)}</button>`
   }));
   showRow(rows.find(x=>x.key===active)?.key||rows[0]?.key);
   sdReveal();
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
   let data=[['ARD','Draft product objective','SoC','SoC Spec (Requirement)','Subsystem','Subsystem Requirement','IP','IP Requirement','Allocation','Proposed owner','Check ID','Check','Condition ID','Condition result','Implementation','IP verification','Verification plan','Suggested next step','Approval','Commit','V8 retest','Linked results','Micro Architecture','Plan revisions','Verification ID','PnR targets']];
   for(let {id,t} of rows){
     let r=sdById.get(id),[a,s,b]=preferred(id,t),w=SD.work[id];
     data.push([a,SD.ard[a].intent,s,SD.soc[s].requirement,b,SD.sub[b].requirement,id,r.criterion,
       SD.links[id][0]===b?'Primary':'Shared',w.proposed_owner,t?.step_id,t?.check_text,t?.condition_id,
       t?sdStates[sdCond(t).result]:'',sdImpl[r.impl],sdStates[r.verdict],w.verification_plan,w.next_action,'',D.sha,sdV8Names[SD.v8.items[id].state],SD.v8.items[id].results.length,
       SD.planning.data.ips[id].plans.map(a=>a.plan).join(' | '),
       SD.planning.data.ips[id].plans.map(a=>SD.planning.data.plans[a.plan].revision).join(' | '),
       SD.planning.data.ips[id].verification,SD.planning.data.ips[id].physical.map(x=>x.physical_id).join(' | ')])
   }
   let cell=x=>'"'+String(x??'').replace(/^[=+\-@\t\r]/,"'$&").replaceAll('"','""')+'"';
   let a=document.createElement('a');
   a.download='sdd-'+(mode?sdOps[mode].replace(' ','-'):'IP')+'-'+rows.length+'.csv';
   a.href=URL.createObjectURL(new Blob(['\uFEFF'+data.map(line=>line.map(cell).join(',')).join('\r\n')],{type:'text/csv;charset=utf-8'}));
   a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1500)
 };
 const openPlan=sdPlanning.bind($('sd'),id=>{
   mode='';reset();active=id;openPlan('',false);refresh();
   $('sd-panel').scrollIntoView({block:'start'})
 });
 cascade(focus);refresh();
 if(initialPlan){openPlan(initialPlan,false);bookmark('sdd/'+initialPlan)}
}
