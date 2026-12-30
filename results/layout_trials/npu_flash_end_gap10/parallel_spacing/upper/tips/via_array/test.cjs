const assert=require('node:assert/strict'), fs=require('node:fs'), vm=require('node:vm')
const src=fs.readFileSync(process.argv[2],'utf8')
const code=src.split('<script>')[1].split('</script>')[0]
const nodes={}
for(const m of src.matchAll(/ id="([^"]+)"/g)){
    assert(!(m[1] in nodes))
    nodes[m[1]]={children:[],appendChild(e){this.children.push(e)},checked:true}
}
vm.runInNewContext(code,{document:{getElementById(k){assert(k in nodes);return nodes[k]},createElement(){return {}}}})
assert.equal(nodes.pick.children.length,53)
const unique=new Set()
for(let i=0;i<53;i++){
    assert.equal(nodes.pick.value,String(i))
    assert.equal((nodes.a.innerHTML.match(/class="error"/g)||[]).length,1)
    assert(!nodes.b.innerHTML.includes('class="error"'))
    for (const name of ['a','b']){
        assert.equal((nodes[name].innerHTML.match(/class="V1 chosen"/g)||[]).length,1)
        assert(!/NaN|undefined|Infinity/.test(nodes[name].innerHTML))
        assert(nodes[name].innerHTML.includes('class="M1"'))
        assert(nodes[name].innerHTML.includes('class="M2"'))
    }
    unique.add(nodes.orig.textContent+nodes.note.textContent)
    nodes.next.onclick()
}
assert.equal(unique.size,53)
assert.equal(nodes.pick.value,'0')
nodes.prev.onclick()
assert.equal(nodes.pick.value,'52')
nodes.pick.value="10"
nodes.pick.onchange()
assert.equal(nodes.pick.value,'10')
for(const [name,cl] of Object.entries({m1:'M1',m2:'M2',vias:'V1 chosen',error:'error'})){
    nodes[name].checked=false
    nodes[name].onchange()
    assert(!nodes.a.innerHTML.includes('class="'+cl+'"'))
    nodes[name].checked=true
    nodes[name].onchange()
    assert(nodes.a.innerHTML.includes('class="'+cl+'"'))
}
console.log('53 unique sites, 106 panels, four visibility controls and navigation checked.')
