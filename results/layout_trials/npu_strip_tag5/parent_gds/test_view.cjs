const fs=require('fs'),assert=require('assert/strict'),vm=require('vm');
const html=fs.readFileSync(process.argv[2],'utf8');
const ids=new Map();
function element(id){
 assert(!ids.has(id));
 const el={id,checked:true,innerHTML:'',textContent:'',setAttribute(k,v){this[k]=v},insertAdjacentHTML(pos,s){
   assert.equal(pos,'beforeend');
   this.innerHTML+=s;
   for(const m of s.matchAll(/id="(\w+)"/g))element(m[1]);
 }};
 ids.set(id,el);
}
for(const m of html.split('<script>')[0].matchAll(/id="(\w+)"/g))element(m[1]);
function get(id){assert(ids.has(id),id);return ids.get(id)}
vm.runInNewContext(html.split('<script>')[1].split('</script>')[0],{document:{getElementById:get}},{timeout:1500});
assert.equal((get('rows').innerHTML.match(/<tr>/g)||[]).length,2);
assert(get('rows').innerHTML.includes('83,351'));
assert(get('hashes').innerHTML.includes('90e1e847b024'));
for(const tile of [0,1])for(const fixed of [false,true]){
 get(tile?'bottom':'top').onclick();
 get(fixed?'new':'old').onclick();
 assert.equal(get('src').textContent,'u_spine:ck_t['+tile+']');
 assert.equal(get('dst').textContent,'tile['+tile+'].u_mac:clk');
 assert.equal(get('result').className,fixed?'':'bad');
 assert(get('coord').innerHTML.includes(tile?'1554.000':'5103.888'));
 assert(get('c').innerHTML.includes(fixed?(tile?'23.3264':'23.3268'):'비교 제외'));
 assert(get('r').innerHTML.includes(fixed?'2.924':'경로 없음'));
 for(const key of ['left','right']){
   const view=get(key);
   assert.equal(view.innerHTML.includes('#d1b0ff'),fixed);
   assert.equal(view.innerHTML.includes('#ffffff'),fixed||key==='left');
   assert(!/undefined|NaN|Infinity/.test(view.innerHTML));
   assert(view.innerHTML.includes('200 nm'));
   if(process.argv[3])fs.writeFileSync(process.argv[3]+'/'+tile+'-'+key+'-'+Number(fixed)+'.svg','<svg xmlns="http://www.w3.org/2000/svg" width="550" height="250" viewBox="'+view.viewBox+'"><rect width="1100" height="500" fill="#112635"/>'+view.innerHTML+'</svg>');
 }
 for(const layer of ['M4','M5','M6','V4','V5','PIN']){
   const el=get('layer'+layer),before=get('left').innerHTML;
   el.checked=false;el.onchange();
   if(layer!=='V5'||fixed)assert.notEqual(get('left').innerHTML,before);
   el.checked=true;el.onchange();
   assert.equal(get('left').innerHTML,before);
 }
}
console.log('Verified both MAC clocks, both versions, six layer toggles, all four RC states and trial counts');
