// Shared, offline renderer. Follow links through the selected IP, never through a sibling.
function makePlanning(catalog, wikiRoot, retest, peer=false) {
  const {plans, ips} = catalog;
  const esc = v => String(v ?? '').replaceAll('&','&amp;').replaceAll('<','&lt;')
    .replaceAll('>','&gt;').replaceAll('"','&quot;');
  const link = (url, label) => `<a href="${esc(url)}" target="_blank" rel="noopener">${esc(label)} ↗</a>`;
  const wiki = (id, label=id) => link(wikiRoot+'trace/'+id+'.md',label);
  const jump = (kind,id,title) => `<button type="button" data-ma-${kind}="${esc(id)}">${esc(title)}</button>`;
  const ref = p => link(wikiRoot+'microarchitecture/'+p.id+'.md','LLM wiki');
  const statuses = {full:'Implemented',partial:'Partial',absent:'Absent',unassessed:'Unassessed',
    pass:'Passed',blocked:'Blocked',gap:'Evidence gap',model:'Model only',not_run:'Not run',
    not_applicable:'Not applicable',accepted:'Block accepted',external:'External test',separate:'Separate review'};
  const label = s => esc(statuses[s] || (s.charAt(0).toUpperCase()+s.slice(1)).replaceAll('_',' '));
  const list = items => `<ul>${items.map(i=>'<li>'+i+'</li>').join('')}</ul>`;
  function description(p) {
    return `<div class="ma-description"><div><b>${esc(p.id)} · ${esc(p.title)}</b>
      <span>${esc(p.state)} · rev ${esc(p.revision.slice(0,10))}</span></div>
      <p><strong>Interface</strong> · ${esc(p.interface)}</p><p>${esc(p.data_flow)}</p>
      <p><strong>Control, limits and open checks</strong> · ${esc(p.control_review)}</p>
      <div>${ref(p)} ${p.reference ? link(p.reference,'Design background') : ''}</div></div>`;
  }
  function steps(r, currentPlan='') {
    const stage = (name,value,detail) => `<details><summary><b>${name}</b><span>${value}</span></summary>${detail}</details>`;
    const plansHere = r.plans.map(a=>plans[a.plan]);
    const n = r.evidence_rows;
    const v = retest(r.id);
    const recheck = v==='required' ? ' · Retest required' : v==='review' ? ' · Review scope' : '';
    const reports = r.tests.map(t=>link(t.url,t.test)+' · '+esc(t.condition_id)+' · '+esc(t.outcome)+
      (t.evaluated_under!==r.id?' · via '+esc(t.evaluated_under):''));
    const board = r.fpga.map(f=>esc(f.probe)+' · '+(f.board_log
      ? link(wikiRoot+'../'+f.board_log,'KV260 · '+f.coverage)+' · '+esc(f.tested)+' Still open · '+esc(f.remaining)
      : 'Build only')+' · '+link(wikiRoot+'../'+f.timing_report,'Vivado timing'));
    const blocks = r.physical.map(b=>[wiki(b.physical_id,b.block),label(b.stage),
      b.report_url ? link(b.report_url,'Historical '+b.historical_stage+' · '+b.historical_run) : '',
      esc(b.physical_review),esc(b.latest_layout)].filter(Boolean).join(' · '));
    const design = r.layout.map(x=>esc(x.path)+' → '+esc(x.block)+' ('+esc(x.relation)+')');
    const isModel = r.implementation==='model';
    const verdict = isModel ? 'Model only' : label(r.verification_status);
    const counts = r.conditions ? ' · '+r.passed+'/'+r.conditions+' criteria passed' : ' · No reviewed criteria';
    return `<div class="ma-steps">
      ${stage('IP Requirement',esc(r.ip),'<p>'+[r.ard,r.soc,r.subsystem,r.ip].map(k=>wiki(k)).join(' → ')+'</p><p>'+esc(r.expectation)+'</p>')}
      ${stage('Micro Architecture',r.plans.map(a=>esc(a.plan)).join(' · '),r.plans.map((a,i)=>
        `<p>${a.plan!==currentPlan?jump('plan',a.plan,'Open '+a.plan):esc(a.plan)} · ${esc(a.role)} · ${esc(a.basis)}</p>`+description(plansHere[i])).join(''))}
      ${stage('RTL Implementation',label(r.implementation)+' · '+r.rtl.length+(r.rtl.length===1?' location':' locations'),
        r.rtl.length?list(r.rtl.map(f=>link(f.url,f.path+' L'+f.line)))+'<p>Locations identify the reviewed code. The implementation assessment applies to this IP.</p>':'<p>No reviewed RTL location for this requirement.</p>')}
      ${stage('Verification',verdict+counts+recheck,`<p>${wiki(r.verification)} · ${n} evidence records</p>`+
        (reports.length?'<p>Distinct checks and test links</p>'+list(reports):'<p>No linked test result in this review.</p>')+
        (board.length?'<p>Separate FPGA evidence</p>'+list(board):''))}
      ${stage('PnR',r.physical.map(b=>label(b.stage)).filter((s,i,a)=>a.indexOf(s)===i).join(' · '),
        list(blocks)+(design.length?'<p>RTL to block mapping</p>'+list(design):'')+
        '<p>Historical block results apply to the named runs only. Product signoff is separate.</p>')}
    </div>`;
  }
  function trace(id) {
    const r = ips[id];
    if (!r) return '';
    return `<section class="ma-card"><h3>Micro Architecture Planning</h3>
      <div class="ma-actions">${r.plans.map(a=>jump('plan',a.plan,a.plan+' · '+plans[a.plan].title)).join('')}</div>
      ${steps(r)}</section>`;
  }
  function plan(mid) {
    const p = plans[mid];
    if (!p) return '';
    const entries = p.members.map(k=>{
      const r=ips[k], role=r.plans.find(a=>a.plan===mid).role;
      return `<div class="ma-member"><div>${peer&&role==='proposed'?wiki(r.ip,k):jump('ip',k,k)} <b>${esc(r.title)}</b> · ${esc(role)}</div>
        ${steps(r,mid)}</div>`;
    });
    return `<section class="ma-card">${description(p)}<h3>IP requirements · ${entries.length}</h3>
      <p>Expand a stage for source lines, test results or physical reports.</p>${entries.join('')}</section>`;
  }
  function search(id) {
    const r=ips[id];
    return JSON.stringify([r.ip,r.verification,r.physical,r.plans.map(a=>{
      const p=plans[a.plan];
      return [a.plan,p.title,p.interface,p.data_flow,p.control_review];
    })]).toLowerCase();
  }
  function picker() {
    return `<div class="ma-picker"><label for="ma-select">Micro Architecture Planning</label>
      <select id="ma-select"><option value="">Browse ${Object.keys(plans).length} plans</option>
      ${Object.values(plans).map(p=>`<option value="${esc(p.id)}">${esc(p.id)} · ${esc(p.title)} (${p.members.length})</option>`).join('')}
      </select><div id="ma-focus"></div></div>`;
  }
  function bind(container,onIP,onPlan) {
    const pick=container.querySelector('#ma-select');
    const focus=container.querySelector('#ma-focus');
    function open(id,scroll=true) {
      if (onPlan) return onPlan(id);
      pick.value = id;
      focus.innerHTML = id ? plan(id) : '';
      if (scroll) pick.scrollIntoView({block:'center'});
    }
    if (pick) pick.onchange=()=>open(pick.value,false);
    container.addEventListener('click',ev=>{
      const b=ev.target.closest('[data-ma-plan],[data-ma-ip]');
      if (!b) return;
      if (b.dataset.maPlan) open(b.dataset.maPlan);
      else onIP(b.dataset.maIp);
    });
    return open;
  }
  return {trace,plan,picker,bind,search};
}
