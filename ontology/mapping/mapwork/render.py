from pathlib import Path
import json
def render(here,raw,p,v8=None,sync=None,planning=None):
 wiki=json.loads((here/'sdd/knowledge.json').read_text())
 if wiki['paths'].keys()!=p['sdd']['links'].keys():
  raise ValueError('Refresh the Knowledge Space mapping for the current IP set')
 p['sdd']['knowledge']=wiki
 p['sdd']['planning']=planning or json.loads((here/'sdd/planning.json').read_text())
 catalog=p['sdd']['planning']['data']
 if catalog['design']!=p['sha'] or not wiki['paths'].keys()<=catalog['ips'].keys():
  raise ValueError('Micro Architecture snapshot does not cover this design')
 v8=v8 or json.loads((here/'sdd/v8.json').read_text())
 if v8['version']!=8 or {k for k,x in v8['items'].items() if x['scope']=='baseline'}!=wiki['paths'].keys():
  raise ValueError('V8 requirements differ from the reviewed IP inventory')
 p['sdd']['v8']=v8
 p['sdd']['sync']=sync or json.loads((here/'sdd/sync81.json').read_text())
 p['sdd']['english']=json.loads((here/'sdd/english.json').read_text())
 head,tail=raw.split('id="data">')
 tail=tail[tail.index('</script>'):]
 h=head+'id="data">___DATA___'+tail
 def sub(a,b):
  nonlocal h
  assert a in h,a
  h=h.replace(a,b,1)
 sub('const names={',"const names={MAP:'매핑',TOPIC:'검토 주제',")
 sub('const label={',"const label={topic:'검토 제안',")
 sub('brief={',"brief={TOPIC:'추가 검토 주제 · 승인 전',")
 sub("let tab='HBF',cur='need/channels'","let tab='MAP',cur=''")
 sub("k==='UC'?fmt","k==='MAP'?fmt(candidates.length):k==='UC'?fmt")
 sub("if(tab==='UC'){idom",'''if(tab==='MAP'){mapView();return}
 if(tab==='UC'){idom''')
 sub("if(tab==='HBF')top=",'''if(tab==='TOPIC')top=note('기존 분류로 구분하기 어려운 공통 조건과 세부 구현을 검토 주제로 묶었습니다. 주제에 연결한 파일은 검토 자료입니다.')
 if(tab==='HBF')top=''')
 sub('related=candidates.filter(r=>r.parent===cur)','related=candidates.filter(r=>targetList(r).includes(cur))')
 sub(" if(k==='HBF'){",''' if(k==='TOPIC'){
   let direct=c.test.filter(t=>G['test/'+t]);
   checks=(cur==='compute/group'?modelChecks():'')+fileList('시험 및 점검 파일',c.test)+fileList('관련 결과',c.results)+
    (direct.length?'<p class="sp sub">기존 시험명과 정확히 일치한 기록입니다. 시험의 적용 범위를 확인하세요.</p>'+list(direct.map(t=>paneltest('test/'+t))):'');
   if(!checks)checks='<p class="sub">해당 주제에 연결된 검증 기록이 없습니다.</p>'
 }
 if(k==='HBF'){''')
 sub(next(line for line in h.splitlines() if line.startswith(" if(related.length)head+=")),''' if(related.length)head+='<div class="tags sp">'+btn('연결 후보 '+related.length+'건', 'id="atarget"','btn')+btn('매핑 목록으로', 'id="aresume"','link')+'</div>';\n''')
 sub("body\n}\nfunction inventory",'''body
 if($('atarget'))$('atarget').onclick=()=>go('MAP','',{parent:cur});
 if($('aresume'))$('aresume').onclick=()=>go('MAP','',{part:'resume'});
}
function inventory''')
 sub("btn('미연결',\u0060onclick=\"go('INV','',{parent:'none'})\"\u0060","btn('신규 연결 374건',\u0060onclick=\"go('MAP','',{pick:'added'})\"\u0060")
 sub("let initial='';",(here/'map.js').read_text()+"\nlet initial='';")
 sub('if(Object.hasOwn(C,initial))','if(index2.has(initial))go("MAP","",{q:initial});else if(Object.hasOwn(C,initial))')
 sub('</style>','''.mapTable{table-layout:fixed}.mapTable th:first-child{width:21%}.mapTable th:nth-child(2){width:37%}.mapTable td{padding:14px 10px;overflow-wrap:anywhere}.mapTable .tag{white-space:normal;text-align:left;overflow-wrap:anywhere}.mapTable .tiny{margin:5px 0}.mapTable details{font-size:12px}.mapPanel input{min-width:165px}.mapPanel .mono{overflow-wrap:anywhere}.mapPanel pre{white-space:pre-wrap;overflow-wrap:anywhere}.mapPanel #msearch{border:1px solid var(--line);border-radius:6px;padding:8px 11px}.mapPanel .pill{white-space:normal}nav button{padding-inline:10px}@media(max-width:850px){.mapTable td:first-child,.mapTable td:nth-child(2){max-width:100%;min-width:0}.mapTable td{padding:5px}.mapPanel #mpage{flex-wrap:nowrap}} </style>''')
 sub('const names={',"const names={AC:'충족 현황',SDD:'SDD (EN)',")
 sub("let tab='MAP',cur=''","let tab='AC',cur=''")
 sub("badges('missing','경로 확인 필요')","badges('missing',tab==='SDD'?'Check source path':'경로 확인 필요')")
 sub("Object.entries(names).map", "Object.entries(sdChrome(tab==='SDD')).map")
 sub("k==='MAP'?fmt","k==='AC'?AC.rows.length:k==='SDD'?'':k==='MAP'?fmt")
 sub("if(tab==='MAP'){mapView();return}", "if(tab==='AC'){acView();return}if(tab==='SDD'){sdView();return}if(tab==='MAP'){mapView();return}")
 sub("let initial='';",(here/'ac/dashboard.js').read_text()+"\nlet initial='';")
 sub('</style>',(here/'sdd/status.css').read_text()+'</style>')
 sub("let initial='';",(here/'sdd/planning.js').read_text()+"\n"+(here/'sdd/status.js').read_text()+"\n"+(here/'sdd/dashboard.js').read_text()+"\nlet initial='';")
 sub('if(index2.has(initial))',"if(initial.startsWith('sdd/'))go('SDD',initial.slice(4));else if(initial.startsWith('ac/')&&acById.has(initial.slice(3)))go('AC',initial.slice(3));else if(index2.has(initial))")
 sub('</style>', (here/'ac/dashboard.css').read_text()+(here/'sdd/dashboard.css').read_text()+(here/'sdd/planning.css').read_text()+'</style>')
 sub("'main @ '+D.sha","'설계 기준 @ '+D.sha")
 sub(" $('app').innerHTML=top+",''' if(tab==='HBF'||tab==='NPU')top=note('아래는 초기 추적 자료입니다. 재시험과 합격 기준을 적용한 결과는 '+btn('충족 현황', "onclick=\\"go('AC','',{domain:'"+tab+"'})\\"", 'tag')+'에서 확인하세요.')+top;
 $('app').innerHTML=top+''')
 sub(" let how=(c.how?",''' if(acById.has(cur))head+='<div class="sp">'+acJump(cur,'합격 기준과 재평가 ↗')+'</div>';
 let how=(c.how?''')
 sub("const names={","const names={DEV:'SoC 현황',FW:'FW 지식 베이스',REG:'레지스터',")
 sub("let tab='AC',cur=''","let tab='DEV',cur=''")
 sub("k==='AC'?AC.rows.length:", "k==='DEV'?'':k==='FW'?KB.guides.length:k==='REG'?KB.regs.length:k==='AC'?AC.rows.length:")
 sub("if(tab==='AC'){acView();return}", "if(['DEV','FW','REG'].includes(tab)){kbView();return}if(tab==='AC'){acView();return}")
 sub("let initial='';",(here/'kb/dashboard.js').read_text()+"\nlet initial='';")
 sub("if(initial.startsWith('sdd/'))","if(initial.startsWith('fw/'))go('FW',initial.slice(3));else if(initial.startsWith('reg/'))go('REG',initial.slice(4));else if(initial.startsWith('sdd/'))")
 sub('</style>',(here/'kb/dashboard.css').read_text()+'</style>')
 sub(' function fill(){\n   let fs=xs.filter',""" function fill(){
   if(tab==='ALL')kbSearch(qq);
   let fs=xs.filter""")
 sub(" $('app').innerHTML=top+", """ if(tab==='ALL')top='<div id="kb-matches"></div>'+top;
 $('app').innerHTML=top+""")
 sub("REG:'레지스터',","REG:'레지스터·ABI',")
 sub('___DATA___',json.dumps(p,ensure_ascii=False,separators=(',',':')).replace('<','\\u003c'))
 return h
