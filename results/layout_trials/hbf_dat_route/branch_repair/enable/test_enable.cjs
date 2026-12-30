const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict')
const page=fs.readFileSync(process.argv[2],'utf8')
assert(!page.includes('/*PAYLOAD*/'))
const element=()=>({
  children:[],dataset:{},innerHTML:'',textContent:'',
  replaceChildren(){this.children=[]},
  appendChild(b){this.children.push(b)},
  setAttribute(k,v){this[k]=v},
  focus(){},
  querySelectorAll(expr){
    assert.equal(expr,'button')
    return [...this.innerHTML.matchAll(/data-id="(\d+)"/g)].map(m=>({...element(),dataset:{id:m[1]}}))
  }
})
const model=Object.fromEntries([...page.matchAll(/\bid="(\w+)"/g)].map(m=>[m[1],element()]))
const doc={getElementById:k=>model[k],createElement:element}
const ctx=vm.createContext({document:doc})
vm.runInContext(page.split('<script>')[1].split('</script>')[0],ctx)
const db=vm.runInContext('db',ctx)
const stages=Object.entries(db.stages)
assert.equal(stages.length,Number(process.argv[3]||2))
let cases=0
for(const [i,[key,s]] of stages.entries()){
  for(const [j,c] of ['SS','TT','FF'].entries()){
    for(const k of [0,1]){
      model.stage.children[i].onclick()
      model.corner.children[j].onclick()
      model.metric.children[k].onclick()
      assert.equal((model.enable.innerHTML.match(/<tr>/g)||[]).length,9)
      for(const [p,ss,hh] of db.enables[c]){assert(model.enable.innerHTML.includes(p));assert(model.enable.innerHTML.includes(ss.toFixed(3)));assert(model.enable.innerHTML.includes(hh.toFixed(3)))}
      assert.equal(model.heat.querySelectorAll('button').length,88)
      assert.equal((model.heat.innerHTML.match(/class="fail/g)||[]).length,k?s.timing[c].hold_endpoints:s.timing[c].setup_endpoints)
      assert.equal((model.heat.innerHTML.match(/ mark"/g)||[]).length,1)
      assert.equal(model.stage.children[i]['aria-pressed'],'true')
      for(let m=0;m<88;m++){
        vm.runInContext('index='+m+';render()',ctx)
        const [b,p,q,x,y]=s.pins[c][m]
        const chosen=model.picked.innerHTML
        assert(chosen.includes('bank['+p+'].u_data.m.col['+q+'].u_ram/raddr['+b+']'))
        assert(chosen.includes(x.toFixed(3))&&chosen.includes(y.toFixed(3)))
        cases++
      }
    }
  }
}
assert.equal(db.chains.length,14)
assert.equal(db.chains.reduce((a,v)=>a+v.removed,0),93)
assert(model.length.textContent.includes('235.41')&&model.length.textContent.includes('141.36'))
console.log('REPORT_TEST_OK',stages.length,cases)
