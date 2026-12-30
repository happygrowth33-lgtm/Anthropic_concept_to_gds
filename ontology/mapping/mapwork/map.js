const labels2=D.labels, groups2=Object.keys(labels2.origin);
const targetList=r=>[r.parent,...(r.related||[])];
const routeItems=candidates.slice().sort((a,b)=>groups2.indexOf(a.origin)-groups2.indexOf(b.origin));
const index2=new Map(routeItems.map(r=>[r.id,[r.id,r.text,r.source,r.context,r.before,r.owner,r.method,r.near,r.note,r.focus?JSON.stringify(r.focus):"",...targetList(r).map(t=>[t,C[t].name,C[t].impl,C[t].test,C[t].results])].join(' ').toLowerCase()]));
const modelChecks=()=>list(D.tagRuns.map(t=>detail(badges(t.outcome==='pass'?'ok':'warn',t.outcome==='pass'?'축소 통과':'실행 차단')+' '+e(t.name)+' · '+e(t.note),'<pre>'+e(t.command)+'\n\n'+e(t.log)+'</pre>')));
let lastmap={};
const mapTarget=(id)=>tag(id,id+' · '+C[id].name);
function mapView(){
 let init=part==='resume'?lastmap:{query:qq,dom:idom,change:pick,scope:'',show:'',target:iparent,page:0};
 let page=init.page||0,per=18,scope=labels2.scope,origin=labels2.origin;
 let pos=candidates.some(x=>x.id===init.query)?init.query:'MAP';bookmark(pos);
 let only={noAC:'합격 기준 미연결',focus:'코드 위치와 확인 내용',three:'RTL·점검·결과 파일 연결',lacking:'관련 자료 일부 또는 전부 없음',review:'신규 검토 주제에 연결',fixed:'기존 상위 항목에 연결',non:'업무·참고 문구',anchor:'기존 문장과 원문 위치 겹침',external:'UCIe 원문 대조 필요',noimpl:'주 대상 구현·분석 파일 없음'};
 let action=(a,b)=>btn(a,'data-preset="'+b+'"','tag');
 $('app').innerHTML=metrics(met('원문 검토 후보','<b>2,137</b>','주 대상 미연결 0건'),met('이번에 연결한 후보','374','기존 항목 173 · 별도 주제 201'),met('주 대상 수정','260','기존 ID와 변경 내역 보존'),met('보조 연결','1,208','중복 집계에서 제외'))+
 '<div class="panel mapPanel"><div class="line"><h2 class="grow">사양과 구현·검증의 연결</h2>'+badges('muted','개별 후보 승인 전')+'</div>'+
 '<p class="sub">대상 이름을 누르면 관련 구현과 시험 기록이 열립니다. 상위 항목의 시험 결과는 개별 후보에 적용하지 않습니다. 기존 제안 993건은 분류 재검토가 남아 있습니다.</p>'+
 detail('연결 자료 현황 · 1,600건에서 RTL과 점검 및 결과 파일 확인','<p class="sub">주 대상과 보조 대상에서 하나 이상의 유효한 파일 경로를 찾았는지 셉니다. 세 파일이 동일한 실행에 속하거나 이 조건이 통과했다는 의미는 없습니다. 운영과 참고 문구도 분모에 포함됩니다.</p>'+dat(['분야','후보','RTL','점검','결과','세 종류 모두'],D.fileSummary.map(v=>[e(v.domain),...['candidates','rtl','checks','results','all_three'].map(k=>fmt(v[k]))])))+
 '<div id="presets" class="tags sp">'+action('신규 374건','added')+action('코드 대조 14건','focus')+action('수정 260건','revised')+action('HBF 읽기 순서','order')+action('그룹 읽기 6건','group')+action('UCIe 프로파일 5건','profile')+action('업무·참고 68건','non')+action('합격 기준 미연결 '+(candidates.length-Object.keys(AC.related).length)+'건','noAC')+action('초기화','all')+'</div>'+
 '<div class="filters" id="mf">'+
 '<input id="msearch" aria-label="매핑 검색" type="search" placeholder="원문, ID, 담당, 파일 또는 시험명 검색" value="'+e(init.query||'')+'">'+
 select('mdom',Object.keys(Q.stats.candidate),init.dom,{},'모든 분야')+select('mchange',groups2,init.change,origin,'모든 변경')+select('mscope',Object.keys(scope),init.scope,scope,'모든 분류')+select('mshow',Object.keys(only),init.show,only,'검토 조건')+'</div>'+
 '<div class="line"><div class="grow" id="mc" aria-live="polite"></div><div id="mpage" class="line"></div></div>'+
 '<div id="mextra"></div><div id="mrows" class="sp"></div><div id="mnext" class="tags sp"></div>'+
 detail('근거 범위와 분류 방법','<p>기존 HBF 기능 50개와 문장 326개, NPU R1~R23, 자동 점검 규칙과 시스템 목표를 재사용했습니다. 별도 주제는 제품 요구사항으로 승인된 항목이 아닙니다. 변경안 374건은 원문 검토 대장에 따로 있으며, 신규 연결 374건과 중복되지 않습니다.</p><p>같은 페이지에서 공백·기호를 정리한 문구가 한 번만 나타나며 원문 행과 상위 대상이 겹친 경우, 비교할 기존 문장을 표시합니다. HBF §6의 5개 프로파일 조건은 목록 머리의 공통 문장에 연결했습니다. UCIe 3.0과 AoU 0.8 전문 대조는 별도입니다.</p>')+
 '</div>';
 function update(){
  let q=$('msearch').value,dom=$('mdom').value,change=$('mchange').value,scopeVal=$('mscope').value,rule=$('mshow').value;
  const cond={noAC:r=>!AC.related[r.id],focus:r=>!!r.focus,three:r=>r.links3==='111',lacking:r=>r.links3!=='111',non:r=>['process','context'].includes(r.scope),review:r=>C[r.parent].kind==='TOPIC',fixed:r=>C[r.parent].kind!=='TOPIC',anchor:r=>r.near.length,external:r=>r.domain==='UCIe'||r.mode==='unconfirmed',noimpl:r=>!C[r.parent].impl.length};
  let rows=routeItems.filter(r=>(!dom||r.domain===dom)&&(!change||r.origin===change)&&(!scopeVal||r.scope===scopeVal)&&(!init.target||targetList(r).includes(init.target))&&(!rule||cond[rule](r))&&(!q||hits(index2.get(r.id),q)));
  let last=Math.max(0,Math.ceil(rows.length/per)-1);page=Math.min(page,last);
  lastmap={query:q,dom,change,scope:scopeVal,show:rule,target:init.target,page};
  $('mc').innerHTML='<strong>'+fmt(rows.length)+'건</strong> &nbsp;'+(init.target?mono(init.target)+' '+btn('대상 해제','id="xfilter"','link'):'<span class="tiny">주 대상 1개씩 집계 · 관련 항목은 별도 표시</span>');
  if($('xfilter'))$('xfilter').onclick=()=>{init.target='';page=0;update()};
  $('mpage').innerHTML=btn('← 이전','id="mprev" '+(page?'':'disabled'))+mono((page+1)+' / '+(last+1))+btn('다음 →','id="mforward" '+(page===last?'disabled':''));
  const move=d=>{page+=d;update();$('mf').scrollIntoView({block:'start'})};
  $('mprev').onclick=()=>move(-1);$('mforward').onclick=()=>move(1);
  $('mextra').innerHTML=rows.length&&rows.every(x=>targetList(x).includes('compute/group'))?'<div class="sp">'+note('<b>그룹 읽기 태그 점검</b>실행 테이블에서 타일별 번호를 확인했습니다. RTL 실행과 스텝 경계는 별도로 확인해야 합니다.')+modelChecks()+'</div>':'';
  $('mrows').innerHTML=!rows.length?'<p class="empty">검색 결과가 없습니다. 필터를 초기화하고 다시 검색하세요.</p>':dat(['출처와 변경','검토할 원문','주 대상과 검토 방법'],rows.slice(page*per,page*per+per).map(r=>{
   let a=C[r.parent], keys=targetList(r);
   let orig=r.page?src(Q.hbf+'#page='+r.page,'OCP '+r.page+'쪽 · §'+r.section):file(r.source+':'+r.locator.slice(1).split('.')[0],r.source+' '+r.locator);
   let chg=r.before&&r.before!==r.parent?'<div class="tiny">이전 '+mono(r.before)+'</div>':'';
   let near=r.near.length?detail('원문 위치가 겹치는 기존 문장 '+r.near.length+'개','<p class="sub">아래 판정은 기존 문장에만 해당합니다.</p>'+list(r.near.map(clause))):'';
   let z=r.focus;
   let acTargets=AC.related[r.id]||[];
   let acLinks=acTargets.length?'<div class="tags sp">'+acTargets.map(k=>acJump(k,'기준 · '+k)+sdLink(k,'SDD ↗')).join('')+'</div>':'<div class="tiny">합격 기준 미연결 · 채택 여부 검토 필요</div>';
   let exact=z?note('<b>'+e(z.label)+'</b>'+e(z.info)+'<div class="sp">'+[...z.impl,...z.check].map(k=>file(k)).join('<br>')+'</div><div class="sp">'+e(z.method)+'</div>',z.label==='프로파일 차이'?'att':''):'';
   let refs=r.related.length?'<div class="tiny">함께 검토</div><div class="tags">'+r.related.map(t=>tag(t,t)).join('')+'</div>':'';
   let linked=keys.filter(t=>C[t].impl.length||C[t].test.length||C[t].results.length);
   let types=['RTL','점검','결과'].filter((_,i)=>r.links3[i]==='1').join(' · ');
   let files=linked.length?detail('관련 파일 보기'+(types?'  /  '+types:''),list(linked.map(t=>'<b>'+e(C[t].name)+'</b>'+fileList('구현·분석',C[t].impl)+fileList('시험·점검',C[t].test)+fileList('결과 자료',C[t].results)))):'<div class="tiny">관련 구현·시험 파일 미등록</div>';
   return ['<b>'+r.domain+'</b> '+badges(r.origin==='added'?'ok':'muted',origin[r.origin])+'<div>'+mono(r.id)+'</div>'+orig+chg,
   '<div class="tiny">'+e(r.context)+'</div>'+e(r.text)+'<div class="tiny">'+e(r.note)+'</div>'+near,
   '<div class="tags">'+mapTarget(r.parent)+'</div><div class="tiny">'+e(scope[r.scope])+' · '+e(r.owner)+' 검토 제안</div>'+(exact||e(r.method))+refs+acLinks+files]
  }),'review mapTable');
  $('mnext').innerHTML=page===last?'':btn('다음 '+Math.min(per,rows.length-(page+1)*per)+'건 보기 →','id="moreRows"');if($('moreRows'))$('moreRows').onclick=()=>move(1)
 }
 $('presets').onclick=ev=>{let x=ev.target.closest('[data-preset]')?.dataset.preset;if(!x)return;
  let args={added:{pick:'added'},revised:{pick:'revised'},order:{parent:'need/read_order'},group:{parent:'compute/group'},profile:{q:'clause/ucie_3366'},all:{},non:{},noAC:{},focus:{}};go('MAP','',args[x]);
  if(['non','focus','noAC'].includes(x)){$('mshow').value=x;$('mshow').onchange()}
 };
 for(let id of ['mdom','mchange','mscope','mshow'])$(id).onchange=()=>{page=0;update()};
 $('msearch').oninput=()=>{page=0;update()};update()
}
