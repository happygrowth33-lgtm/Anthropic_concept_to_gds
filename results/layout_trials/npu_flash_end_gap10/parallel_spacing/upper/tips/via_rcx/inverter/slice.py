"""Recover only the four referenced leaf cells directly from a full GDS."""
from pathlib import Path
import mmap,struct,sys
from patch import text,record
from choose import gate,strong,long,short

def cut(src,dst):
    with src.open('rb') as f,mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ) as m:
        p=m.find(record(0x0502,b'0'*24)[:4])
        assert p>0 and p<4096
        pieces=[m[:p]]
        for cell in (gate,strong,long,short):
            key=text(0x0606,cell)
            a=m.find(key)
            assert a>0 and m.find(key,a+1)<0
            s=a-28
            assert m[s:s+4]==b'\x00\x1c\x05\x02'
            j=s
            while True:
                size,kind=struct.unpack('>HH',m[j:j+4])
                assert size>=4 and j-s<1000000 and kind not in (0x0a00,0x0b00)
                j+=size
                if kind==0x0700:break
            pieces.append(m[s:j])
        pieces.append(record(0x0400))
        dst.write_bytes(b''.join(pieces))

if __name__=='__main__':
    if not __debug__:raise ValueError()
    cut(*map(Path,sys.argv[1:]))
