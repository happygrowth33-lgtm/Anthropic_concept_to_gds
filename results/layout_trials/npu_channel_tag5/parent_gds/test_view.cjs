'use strict'
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict')
const html=fs.readFileSync(process.argv[2],'utf8')
const dom=Object.create(null)
for(const m of html.matchAll(/\bid="([^"]+)"/g)){
 assert(!(m[1] in dom))
 dom[m[1]]={checked:m[1]==='neighbors',value:'',innerHTML:'',setAttribute(k,v){this[k]=v}}
}
const ctx=vm.createContext({document:{getElementById(n){assert(n in dom,n);return dom[n]}}})
vm.runInContext(html.split('<script>')[1].split('</script>')[0],ctx)
const run=s=>vm.runInContext(s,ctx)
function svg(name){
 const v=dom.drawing.innerHTML
 assert(!/NaN|undefined|Infinity|<script/.test(v))
 if(process.argv[3])fs.writeFileSync(process.argv[3]+'/'+name+'.svg','<svg xmlns="http://www.w3.org/2000/svg" width="436" height="476"><rect width="436" height="476" fill="#0b1f30"/><style>text{font-family:monospace;font-size:13px;fill:#d0e6f1}.dim{font-size:11px;fill:#9cb2c3}</style>'+v+'</svg>')
}
assert.equal(run('list.length'),2230)
assert.equal(dom.caption.textContent,'l_d[1170]')
assert.match(dom.rc.innerHTML,/41\.0007/)
svg('signal')
dom.edited.checked=true;dom.edited.onchange();assert.equal(run('list.length'),10)
for(let i=0;i<10;i++){
 assert.equal(run('paths[selected].f'),true)
 assert.equal((dom.rc.innerHTML.match(/class="better"/g)||[]).length,2)
 dom.next.onclick()
}
assert.equal(dom.caption.textContent,'l_d[1170]')
dom.prev.onclick();dom.edited.checked=false;dom.query.value='clk_f';dom.query.oninput()
assert.equal(dom.caption.textContent,'clk_f')
dom.query.value='ZZZ';dom.query.oninput();assert(dom.next.disabled)
dom.query.value='';dom.query.oninput();assert.equal(run('list.length'),2230)
dom.neighbors.checked=false;dom.neighbors.onchange()
run('for(let i=0;i<paths.length;i++){selected=i;signalView();if(!paths[i].c.every(Number.isFinite)||/NaN|Infinity|undefined/.test($("drawing").innerHTML+$("rc").innerHTML))throw Error(i)}')
dom.power.onclick()
assert.equal((dom.drawing.innerHTML.match(/#ffe5a9/g)||[]).length,85)
assert.match(dom.spec.textContent,/396,696/)
svg('standard')
dom.edge.onclick();assert.match(dom.spec.textContent,/312/)
assert.equal((dom.drawing.innerHTML.match(/#ffe5a9/g)||[]).length,80)
svg('edge')
dom.regular.onclick();dom.signal.onclick()
assert.equal(dom.signals.hidden,false);assert.equal(dom.rails.hidden,true)
console.log('VIEW_OK 2230 routes, 10 changed, 85 and 80 cuts, filters and mode changes')
