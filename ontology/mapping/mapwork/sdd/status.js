// Shared, offline-first V8.1 panel. Never render remote text as HTML.
function syncView(state) {
 const repos={knowledge:'soc_knowledge_space',design:'Anthropic_concept_to_gds'};
 const names={knowledge:'Knowledge',design:'Design'};
 const escape=v=>String(v??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
 const commit=(side,sha)=>`<a href="https://github.com/happygrowth33-lgtm/${repos[side]}/commit/${encodeURIComponent(sha)}" target="_blank" rel="noopener noreferrer">${escape(sha.slice(0,8))}</a>`;
 const date=s=>s.slice(0,16).replace('T',' ')+' UTC';
 const pending=Object.entries(state.items).filter(([,x])=>x.pending.length);
 const mismatches=state.mismatches;
 const affected=new Set(mismatches.map(row=>row[0]));
 const label=mismatches.length?'DB mismatch':pending.length?'Review pending':'DBs aligned';
 const versions=r=>Object.entries(r.history).map(([side,rows])=>names[side]+' v'+rows.at(-1).version).join(' · ');
 const issue=row=>`<div class="sx-diff"><b>${escape(row[0])} · ${escape(row[1])}</b> &nbsp; Knowledge &nbsp;${escape(row[2])} · Design &nbsp;${escape(row[3])}</div>`;
 function detail(id){
   if(!Object.hasOwn(state.items,id))return '';
   const r=state.items[id];
   const lines=Object.entries(r.history).flatMap(([side,rows])=>rows.slice().reverse().map(v=>
     `<div class="sx-row"><b>${names[side]} v${v.version}</b> ${commit(side,v.commit)} · ${escape(v.date.slice(0,10))} · ${escape(v.change)} · ${escape(v.fields.join(', '))}${v.hash?' · '+escape(v.hash.slice(0,12)):''}</div>`));
   const notices=[...r.pending,...(affected.has(id)?['DB mismatch']:[])];
   return `<details class="sx-record"><summary>Requirement history · ${escape(versions(r)||'No record')}${notices.length?' · '+escape(notices.join(' / ')):''}</summary>
     ${r.title?'<p>'+escape(r.title)+'</p>':''}
     <p>Mapping · ${escape(r.method)}${r.links.length?' → '+escape(r.links.join(', ')):''}
     ${r.targets.length?' · '+escape(r.targets.join(', ')):''}
     ${r.candidates.length?'<br>Review candidates · '+escape(r.candidates.join(', ')):''}</p>
     ${mismatches.filter(x=>x[0]===id).map(issue).join('')}${lines.join('')}</details>`;
 }
 function overview(){
   const kind=mismatches.length?'bad':pending.length?'warn':'ok';
   return `<section class="sx-panel" aria-label="Sync Status">
     <details class="sx-container">
     <summary><span class="sx-flag ${kind}"><span></span>Sync Status · ${label}</span>
     <span>Last sync <b>${date(state.synced_at)}</b></span>
     <span>Pending changes <b>${pending.length}</b></span><span>DB differences <b>${mismatches.length}</b></span>
     <span class="sx-more">V8.1 · Details</span></summary>
     <div class="sx-body">
     <div class="sx-lead"><b>Source commits</b> ${Object.keys(repos).map(side=>names[side]+' '+commit(side,state.inputs[side])).join(' · ')}
     <button type="button" data-sx-compare>Compare live on GitHub</button></div>
     <div role="status" data-sx-result>Last sync records publication of this local snapshot. Compare both main branches to check for a newer publication.</div>
     <p>Compared ${state.compared} shared IPs · Snapshot ${escape(state.fingerprint.slice(0,12))}. Pending changes track requirement revisions since the V8 baseline. Retests and formal approval are separate.</p>
     <p>Catalog commits · ${Object.keys(repos).map(side=>names[side]+' '+commit(side,state.sources[side])).join(' · ')}</p>
     ${mismatches.length?'<h3>Database differences</h3>'+mismatches.map(issue).join(''):''}
     <div class="sx-lead"><b>Requirement versions and mappings</b>
       <input data-sx-search type="search" aria-label="Search versions" placeholder="Requirement ID, title or IP">
       <select data-sx-filter aria-label="Filter versions">
       <option value="pending">Pending changes</option><option value="all">All requirements</option>
       <option value="new">New requirements</option><option value="drift">DB differences</option></select></div>
     <div class="sx-list" data-sx-list></div>
     </div></details></section>`;
 }
 function list(panel){
   const q=panel.querySelector('[data-sx-search]').value.trim().toLowerCase();
   const filter=panel.querySelector('[data-sx-filter]').value;
   const entries=Object.entries(state.items).filter(([key,r])=>
     (filter==='all'||(filter==='pending'&&r.pending.length)||(filter==='new'&&r.scope==='new')||
      (filter==='drift'&&affected.has(key))) &&
     [key,r.title,...r.links,...r.targets,...r.candidates].join(' ').toLowerCase().includes(q));
   panel.querySelector('[data-sx-list]').innerHTML=entries.map(([k,r])=>
     `<div class="sx-entry"><b>${escape(k)}</b> · ${escape(r.scope)} · ${escape(r.method)}${detail(k)}</div>`).join('')||
       (filter==='pending'&&!q?'No pending requirement changes. Select All requirements to browse versions.':'No matching requirements.');
 }
 async function compare(panel,button){
   const status=panel.querySelector('[data-sx-result]');
   button.disabled=true;
   status.textContent='Reading published snapshots…';
   try{
     const [knowledge,design]=await Promise.all(Object.values(repos).map(async repo=>{
       const path=repo===repos.design?'ontology/mapping/mapwork/sdd/sync81.json':'sync/state.json';
       const reply=await fetch('https://api.github.com/repos/happygrowth33-lgtm/'+repo+'/contents/'+path+'?ref=main',
         {headers:{Accept:'application/vnd.github.raw+json'},credentials:'omit',cache:'no-store',signal:AbortSignal.timeout(15000)});
       if(!reply.ok)throw Error();
       const data=await reply.json();
       if(data.version!=='8.1'||!/^[a-f0-9]{64}$/.test(data.fingerprint))throw Error();
       return data.fingerprint;
     }));
     status.textContent=knowledge!==design?'Publications differ. Check the two GitHub Actions runs.':
       knowledge!==state.fingerprint?'The repositories agree on a different publication. Download the latest dashboard.':
       'Both published snapshots match this dashboard. Checked '+date(new Date().toISOString())+'.';
   }catch{
     status.textContent='Live comparison unavailable. Showing the saved snapshot. Check connectivity and GitHub API limits.';
   }finally{button.disabled=false}
 }
 document.addEventListener('toggle',event=>{
   const el=event.target;
   if(el.matches('.sx-container')&&el.open)list(el);
 },true);
 document.addEventListener('input',event=>{
   if(event.target.matches('[data-sx-search],[data-sx-filter]')){
     const el=event.target.closest('.sx-panel');
     if(event.target.matches('[data-sx-search]')&&event.target.value)el.querySelector('[data-sx-filter]').value='all';
     list(el)
   }
 });
 document.addEventListener('click',event=>{
   if(event.target.matches('[data-sx-compare]'))compare(event.target.closest('.sx-panel'),event.target)
 });
 return {overview,detail}
}
