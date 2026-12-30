const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict')
const body=fs.readFileSync(process.argv[2],'utf8')
const code=body.split('<script>')[1].split('</script>')[0]
const ids={},calls=[]
const ctx=new Proxy({},{get(target,k){return (...args)=>{calls.push(k);for(let n of args)if(typeof n==='number')assert(Number.isFinite(n))}}})
for(let [,id] of body.matchAll(/id="([^"]+)"/g))ids[id]={children:[],attrs:{},appendChild(x){this.children.push(x)},getContext(){return ctx},setAttribute(k,v){this.attrs[k]=v}}
const sandbox={document:{getElementById:k=>ids[k],createElement:()=>({})}}
vm.runInNewContext(code+'\nthis.result=data',sandbox)
assert.equal(ids.site.children.length,37)
const data=sandbox.result
assert.equal(data.id,'6838c1aa9f5ea0f8')
assert.deepEqual(Array.from(data.maps,a=>a.length),[8802,398,62])
for(let stage of [0,1,2]){
  ids['b'+stage].onclick()
  assert.equal(ids['b'+stage].attrs['aria-pressed'],'true')
}
assert.match(ids.desc.textContent,/16건.*46건/)
for(let i=0;i<37;i++){
  assert.equal(Number(ids.site.value),i)
  assert(ids.names.textContent.includes(data.sites[i].a))
  ids.before.onclick()
  assert.equal(ids.before.attrs['aria-pressed'],'true')
  ids.after.onclick()
  if(i<6){
    assert(data.sites[i].geo.some(b=>b[4]===4))
    assert(data.sites[i].local[0].length>data.sites[i].local[2].length)
  }else assert(data.sites[i].local[2].length>=2)
  ids.next.onclick()
}
assert.equal(ids.site.value,'0')
ids.prev.onclick()
assert.equal(ids.site.value,'36')
ids.site.onchange({target:{value:'7'}})
assert.equal(ids.site.value,'7')
assert(calls.includes('strokeRect')&&calls.includes('fillRect'))
console.log('Checked 3 stages, 37 sites, 74 detailed views and selection controls')
