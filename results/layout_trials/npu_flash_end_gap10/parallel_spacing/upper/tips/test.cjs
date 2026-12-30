const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict')
const body=fs.readFileSync(process.argv[2],'utf8')
const code=body.split('<script>')[1].split('</script>')[0]
const ids={},calls=[]
const ctx=new Proxy({},{get(target,k){return (...args)=>{calls.push(k);for(let n of args)if(typeof n==='number')assert(Number.isFinite(n))}}})
for(let [,id] of body.matchAll(/id="([^"]+)"/g))ids[id]={children:[],attrs:{},appendChild(x){this.children.push(x)},getContext(){return ctx},setAttribute(k,v){this.attrs[k]=v}}
const sandbox={document:{getElementById:k=>ids[k],createElement:()=>({})}}
vm.runInNewContext(code+'\nthis.result=data',sandbox)
assert.equal(ids.site.children.length,31)
const data=sandbox.result
assert.equal(data.id,'a513e062a30b3038')
assert.deepEqual(Array.from(data.maps,a=>a.length),[8802,398,62,24,0])
for(let stage of [0,1,2,3,4]){
  ids['b'+stage].onclick()
  assert.equal(ids['b'+stage].attrs['aria-pressed'],'true')
}
assert.match(ids.desc.textContent,/0건.*0건/)
for(let i=0;i<31;i++){
  assert.equal(Number(ids.site.value),i)
  assert(ids.names.textContent.includes(data.sites[i].a))
  ids.before.onclick()
  assert.equal(ids.before.attrs['aria-pressed'],'true')
  ids.after.onclick()
  assert(data.sites[i].local[0].length>=2)
  assert.equal(data.sites[i].local[1].length,0)
  assert(data.sites[i].mod.length>0)
  assert.notEqual(JSON.stringify(data.sites[i].geo[0]), JSON.stringify(data.sites[i].geo[1]))
  assert.match(ids.text.textContent,/0건/)
  ids.next.onclick()
}
assert.equal(ids.site.value,'0')
ids.prev.onclick()
assert.equal(ids.site.value,'30')
ids.site.onchange({target:{value:'7'}})
assert.equal(ids.site.value,'7')
assert(calls.includes('strokeRect')&&calls.includes('fillRect'))
console.log('Checked 5 stages, 31 sites, 62 detailed views and selection controls')
