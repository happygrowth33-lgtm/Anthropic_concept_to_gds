"""Explore tip changes in the projected upper stream before a full export."""
from tips import *
from overlay_top import shape
import mmap,hashlib
def choose(pairs,clocks=False,other=()):
    work={}
    for p in pairs:
        if not clocks and p['a']['kind']!='SIGNAL':continue
        if p['id'] in other:continue
        options=[]
        for side in 'ab':
            for what in ['trim','extra']:
                if what not in p[side]:continue
                op=p[side][what]
                options.append((0 if cells(op) in work else 1,op.get('trim',op.get('extension')),side,op))
        if not options:raise ValueError(p['id'])
        op=min(options,key=lambda o:o[:3])[-1]
        work[cells(op)]=op
    return list(work.values())
def write(src,dest,items):
    footer=b'\x00\x04\x07\x00\x00\x04\x04\x00'
    assert len({cells(o) for o in items})==len(items)
    with src.open('rb') as f,mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ) as m,dest.open('xb') as out:
        pos=m.rfind(b'\x06\x06npu_flash_end\0')
        assert pos>0 and m[-8:]==footer
        cuts=[]
        for op in items:
            assert clear(op['delta'])
            if not 'trim' in op:continue
            n,k=op['net'],op['layer']
            old=draw(n,k,op['box'])
            new=draw(n,k,op['reduced']) if op['reduced'] else b''
            i=m.find(old,pos)
            assert i>pos and len(new) in (0,len(old)) and m.find(old,i+1)<0,(n,k,op['box'])
            cuts.append((i,new,len(old)))
        j=0
        for i,block,oldsize in sorted(cuts)+[(len(m)-8, b'',0)]:
            assert i>=j
            while j<i:
                a=min(i,j+1048576);out.write(m[j:a]);j=a
            out.write(block);j+=oldsize
        for op in items:
            if 'extension' in op:out.write(shape(op))
        out.write(footer)
    with dest.open('rb') as f:
        print('Exported',dest.name,len(items),'tips',sum(item.get('extension',0)-item.get('trim',0) for item in items),'nm',hashlib.file_digest(f,'sha256').hexdigest(),flush=True)
def test(base,folder):
    pairs=json.loads((folder/'possible.json').read_text())
    for tag,clocks in [('signals',False),('mixed',True)]:
        items=choose(pairs,clocks)
        (folder/(tag+'.edits')).write_text(json.dumps(items,indent=1)+'\n')
        write(base,folder/(tag+'.gds'),items)
if __name__=='__main__':test(*map(Path,sys.argv[1:]))
