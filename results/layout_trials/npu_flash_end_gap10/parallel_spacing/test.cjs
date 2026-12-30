const assert = require('node:assert/strict')
const vm = require('node:vm')
const page = require('node:fs').readFileSync(process.argv[2], 'utf8')
assert(!page.includes('@@DATA@@'))
const limited=page.includes('클록 3개 수정안')
const count=limited?513:512
const ids = Object.fromEntries([...page.matchAll(/ id="([a-zA-Z]+)"/g)].map(m=>[m[1],{}]))
for (let i=0;i<4;i++) ids['s'+i]={setAttribute(k,v){this[k]=v}}
Object.assign(ids.pick,{replaceChildren(...options){this.items=options;this.selectedIndex=options.length?0:-1},selectedIndex:0})
Object.defineProperties(ids.pick,{length:{get(){return this.items.length}},value:{get(){return String(this.items[this.selectedIndex]?.value??'')}}})
ids.query.value=''
const context={document:{getElementById:k=>ids[k]}, Option:class{constructor(title,value){this.title=title;this.value=value}}}
vm.runInNewContext(page.match(/<script>(.*?)<\/script>/s)[1],context)
assert.equal(ids.pick.length,count)
assert(ids.place.textContent.includes('l_d[56]'))
assert(ids.example.textContent.includes('44 nm'))
for (let i=0;i<4;i++){
 ids['s'+i].onclick()
 assert.equal((ids.map.innerHTML.match(/<circle /g)||[]).length,[1044,58,limited?6:4,0][i])
 assert.equal(ids['s'+i]['aria-pressed'],'true')
}
for(let k=0;k<count;k++){
 assert(ids.before.innerHTML.includes('50 nm')&&ids.after.innerHTML.includes('50 nm'))
 assert(ids.before.innerHTML+ids.after.innerHTML)
 assert(!(ids.before.innerHTML+ids.after.innerHTML).match(/NaN|undefined/))
 assert.notEqual(ids.before.innerHTML,ids.after.innerHTML)
 ids.next.onclick()
}
assert.equal(ids.pick.selectedIndex,0)
ids.prev.onclick()
assert.equal(ids.pick.selectedIndex,count-1)
ids.query.value='does-not-exist'
ids.query.oninput()
assert.equal(ids.pick.length,0)
assert(ids.next.disabled)
ids.query.value='net1443'
ids.query.oninput()
assert(ids.pick.length>=1&&ids.place.textContent.includes('단축'))
ids.query.value='_07859__s2'
ids.query.oninput()
assert(ids.place.textContent.includes('클록망'))
console.log('Viewer tests passed for',count,'sites, steps, search, clock flag, empty results and wraparound')
