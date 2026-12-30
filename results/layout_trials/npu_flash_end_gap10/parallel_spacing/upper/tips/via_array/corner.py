"""Centre one adjacent OAI21 Y contact on the 18 nm M1 leg of the pin."""
import json
from pathlib import Path
import sys
import center
import mmap

if not __debug__:
    raise RuntimeError('Use assertions')

# The adjacent FS OAI21x1 occurs in the same measurement core as _10760_.
extra=('_10761_', '_07713_',579141,1311345,579321)


def test(src,dst):
    if src.suffix=='.def':
        with src.open() as f:
            assert any(line.strip() == '- _10761_ OAI21x1_ASAP7_75t_R + PLACED ( 579096 1311120 ) FS ;' for line in f)
    driver,net,x,y,u=extra
    isdef=src.suffix=='.def'
    assert src.suffix==dst.suffix and src.suffix in ('.def','.gds')
    def items(a):
        if isdef:
            return [center.defvia(a,y),center.defpath(a,y,u)]
        return [center.via(a,y),center.netpath(net,a,y,u)]
    changes=[]
    with src.open('rb') as f,mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ) as whole:
        start=whole.find(b'\nNETS 29430 ') if isdef else whole.rfind(b'\x06\x06npu_flash_end\0')
        assert start>0
        for a,b in zip(items(x),items(x-18)):
            i=whole.find(a,start)
            assert i>start and whole.find(a,i+1)<0 and whole.find(b,start)<0 and len(a)==len(b)
            if isdef:
                h=whole.rfind(b'\n    - ',start,i)
                assert whole[h:i].startswith(b'\n    - _07713_ ') and b'( _10761_ Y )' in whole[h:i]
            changes.append((i,a,b))
        with dst.open('xb') as w:
            prev=0
            for i,a,b in sorted(changes):
                assert i>=prev
                w.write(memoryview(whole)[prev:i])
                w.write(b)
                prev=i+len(a)
            w.write(memoryview(whole)[prev:])
    return dict(before=center.digest(src),after=center.digest(dst),shift_nm=-18,
                changes=[[i,a.hex(),b.hex()] for i,a,b in sorted(changes)])


if __name__=='__main__':
    a,b=map(Path,sys.argv[1:3])
    results=test(a,b)
    assert len(results['changes'])==2 and results['shift_nm']==-18
    b.with_suffix(b.suffix+'.edits.json').write_text(json.dumps(results,indent=1)+'\n')
    print(b, results['after'])
