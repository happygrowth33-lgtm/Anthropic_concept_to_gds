"""Centre two VIA12 contacts on mirrored OR3 output pins without changing logic."""
from pathlib import Path
import hashlib
import json
import mmap
import struct
import sys

if not __debug__:
    raise RuntimeError('Use assertions')

# Driver, signal, original VIA12 centre and the other M2 endpoint x, nm
sites = [('_13213_', '_04206_',579429,1267605,579465),
         ('_13175_', '_04191_',581373,1268235,581301)]


def digest(p):
    with p.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def xy(x,y):
    return struct.pack('>ii',4*x,4*y)


def netpath(net,x,y,u):
    return (bytes.fromhex('00040900 00060d020014 00060e020000 000621020002 00080f0300000048 00141003')
            + xy(min(u,x),y)+xy(max(u,x),y)+bytes.fromhex('00062b020001 000c2c06')
            + net.encode()+b'\x00'+bytes.fromhex('00041100'))


def via(x,y):
    return bytes.fromhex('00040a00 000e1206') + b'VIA_VIA12\0' + bytes.fromhex('000c1003') + xy(x,y) + bytes.fromhex('00041100')


def defpath(x,y,u):
    return f'M2 ( {min(x,u)} {y} ) ( {max(x,u)} * )'.encode()


def defvia(x,y):
    return f'M1 ( {x} {y} ) VIA12'.encode()


def move(src,dst,offset,fmt):
    operations = []
    with src.open('rb') as fp, mmap.mmap(fp.fileno(),0,access=mmap.ACCESS_READ) as raw:
        if fmt=='gds':
            first=raw.rfind(b'\x06\x06npu_flash_end\0')
        else:
            assert fmt=='def'
            first=raw.find(b'\nNETS 29430 ')
        assert first>0
        for cell,net,x,y,u in sites:
            def positions(a):
                if fmt=='gds':
                    return [via(a,y),netpath(net,a,y,u)]
                return [defvia(a,y),defpath(a,y,u)]
            for old,new in zip(positions(x),positions(x+offset)):
                index=raw.find(old,first)
                assert index>first and raw.find(old,index+1)<0, (net,old,index)
                assert raw.find(new,first)<0 and len(old)==len(new)
                if fmt=='def':
                    row=raw.rfind(b'\n    - ',first,index)
                    assert raw[row:row+len(net)+8].startswith(b'\n    - '+net.encode()+b' ')
                    assert b'( '+cell.encode()+b' Y )' in raw[row:index]
                operations.append((index,old,new))
        with dst.open('xb') as f:
            pos=0
            for index,old,new in sorted(operations):
                assert pos<index
                f.write(memoryview(raw)[pos:index])
                f.write(new)
                pos=index+len(old)
            f.write(memoryview(raw)[pos:])
    assert dst.stat().st_size==src.stat().st_size and len(operations)==4
    return dict(before=digest(src),after=digest(dst),shift_nm=offset,
                changes=[(i,a.hex(),b.hex()) for i,a,b in sorted(operations)])


if __name__=='__main__':
    source, result = map(Path,sys.argv[1:3])
    shift=int(sys.argv[3])
    assert -12<=shift<=-5
    report=move(source,result,shift,result.suffix[1:])
    result.with_suffix(result.suffix+'.json').write_text(json.dumps(report,indent=1)+'\n')
    print(result.name,report['after'])
