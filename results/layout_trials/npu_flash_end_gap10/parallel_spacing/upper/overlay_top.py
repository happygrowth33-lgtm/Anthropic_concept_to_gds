"""Append net-labelled, overlapping rectangles to the upper parent tracks, byte-preserving
all previous geometry. This writes a trial stream only. Keep the source intact.
"""
from pathlib import Path
import struct,json,hashlib,sys,shutil

def record(kind,payload=b''):
    if len(payload)%2:payload+=b'\0'
    return struct.pack('>HH',len(payload)+4,kind)+payload

def shape(m):
    layer=m['layer']
    assert layer in (40,50) and m['net'] not in ('.','VDD','VSS','clk','rst_n')
    x,y,r,t=m['box']
    a,b,c,d=(x,y,r,t) if layer==40 else (y,x,t,r)
    low,high=m['old']
    assert b+12==m['track']==d-12 and 0<m['extension']<=105
    assert min(c,high)-max(a,low)>=min(44,high-low)>0
    assert max(c-high,0)+max(low-a,0)==m['extension'] and 1096000<=y<t<=1346544
    assert 0<=x<r<=649728
    xy=[x,y,x,t,r,t,r,y,x,y]
    return b''.join([record(0x800),record(0xd02,struct.pack('>H',layer)),
                     record(0xe02,b'\0\0'),record(0x1003,struct.pack('>10i',*(v*4 for v in xy))),
                     record(0x2b02,b'\0\1'),record(0x2c06,m['net'].encode()),record(0x1100)])

def patch(source,plan,dest):
    patches=json.loads(plan.read_text())
    additions=b''.join(shape(m) for m in patches)
    footer=b'\x00\x04\x07\x00\x00\x04\x04\x00'
    assert len(patches)==len({(m['layer'],*m['box']) for m in patches})
    with source.open('rb') as f, dest.open('xb') as out:
        n=source.stat().st_size-8
        while n>0:
            block=f.read(min(2**20,n))
            assert block
            out.write(block)
            n-=len(block)
        assert f.read()==footer
        out.write(additions+footer)
    with dest.open('rb') as f:
        print('OVERLAY',len(patches),len(additions),hashlib.file_digest(f,'sha256').hexdigest())
if __name__=='__main__':patch(*map(Path,sys.argv[1:]))
