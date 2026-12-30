// Execute the offline controls against a minimal DOM and inspect SVG outputs.
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const html=fs.readFileSync(process.argv[2],'utf8');
const expected=Number(process.argv[3]||3);
assert.equal((html.match(/<script>/g)||[]).length,1);
const script=html.split('<script>')[1].split('</script>')[0];
const element=()=>({options:[],textContent:'',innerHTML:'',value:'',appendChild(el){this.options.push(el)},addEventListener(key,fn){this[key]=fn}});
const el=Object.fromEntries([...html.matchAll(/\bid="([^"]+)"/g)].map(m=>[m[1],element()]));
const document={getElementById:id=>el[id],createElement:element};
const sandbox=vm.createContext({document});
vm.runInContext(script,sandbox,{timeout:4000});
assert.equal(el.net.options.length,77);
assert.equal((el.timing.innerHTML.match(/<tr>/g)||[]).length,expected);
assert.match(el.timing.innerHTML,/56 →/);
assert.ok(html.includes("u_wr.bank[1].u_data.m.col[3].u_ram/raddr[1]"));
function check(){
 for(const [idx,name] of ['old','mod'].entries()){
  assert.ok(!/NaN|undefined|Infinity/.test(el[name].innerHTML));
  assert.ok(el[name].innerHTML.includes('url(#clip'+idx+')'));
  assert.doesNotMatch(el['m'+idx].innerHTML,/NaN|undefined/);
 }
}
function write(name){
 if(!process.argv[4])return;
 const svg='<svg xmlns="http://www.w3.org/2000/svg" width="1020" height="425" viewBox="0 0 1020 425"><rect width="1020" height="425" fill="white"/>'+el.old.innerHTML+'<g transform="translate(510,0)">'+el.mod.innerHTML+'</g></svg>';
 fs.writeFileSync(process.argv[4]+'/'+name+'.svg',svg)
}
check();assert.match(el.delta.textContent,/4개/);assert.match(el.delta.textContent,/40\.6%/);
write('extra');el.net.value='all';el.net.change();check();
assert.match(el.delta.textContent,/73개/);assert.match(el.delta.textContent,/39\.7%/);write('all');
for(const item of el.net.options){
 el.net.value=item.value;el.net.change();check();
 if(item.textContent==='net15243')write('net15243');
}
for(const r of ['edge','fit','die','bank']){
 el.net.value='all';el.region.value=r;el.region.change();
 for(let k=1;k<=7;k++){el.layer.value=String(k);el.layer.change();check()}
}
assert.ok(el.pass.options.length>=2);
el.region.value='edge';el.layer.value='all';el.net.value='all';
for(const item of el.pass.options){
 el.pass.value=item.value;el.pass.change();check();
 assert.equal((el.old.innerHTML.match(/fill="#cb3140"/g)||[]).length,Number(item.textContent.match(/단락 (\d+)건/)[1]));
 assert.doesNotMatch(el.mod.innerHTML,/cb3140/);
}
el.pass.value='26';el.layer.value='4';el.layer.change();assert.doesNotMatch(el.old.innerHTML,/cb3140/);
el.layer.value='6';el.region.value='edge';el.layer.change();write('edge');
assert.equal((el.old.innerHTML.match(/fill="#cb3140"/g)||[]).length,14);
assert.equal((el.mod.innerHTML.match(/fill="#cb3140"/g)||[]).length,0);
el.show.checked=false;el.show.change();assert.doesNotMatch(el.old.innerHTML,/cb3140/);
el.reset.click();assert.equal(el.net.value,'ss');assert.equal(el.show.checked,true);
console.log('Viewer OK',el.net.options.length,'paths and groups, 4 regions, 7 layers, 14 historical locations,',expected,'corner(s)');
