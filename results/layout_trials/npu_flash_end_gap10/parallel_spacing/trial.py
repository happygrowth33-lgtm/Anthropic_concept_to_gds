"""Preserve every existing cell and via. Extend selected track ends and
trim only the outer 1 nm from each of two existing M4 patches beyond VIA34.
"""
import hashlib,json,mmap,sys,struct,os
from pathlib import Path
from overlay import patch,record
TRIMS=[('net1443',382689,53628),('u_rd.e_d[1680]',525393,75468)]
def cap(net,x,y,length):
    l,r,b,t=x+20,x+length,y-12,y+12
    assert length in (52,53)
    xy=struct.pack('>10i',*(v*4 for v in [l,b,l,t,r,t,r,b,l,b]))
    return b''.join([record(0x800),record(0xd02,struct.pack('>H',40)),record(0xe02,b'\0\0'),
                 record(0x1003,xy),record(0x2b02,b'\0\1'),record(0x2c06,net.encode()),record(0x1100)])

def trial(src,plan,dest):
    patch(src,plan,dest)
    with dest.open('r+b') as f, mmap.mmap(f.fileno(),0) as m:
        start=m.rfind(b'\x06\x06npu_flash_end\0')
        assert start>0
        for net,x,y in TRIMS:
            old=cap(net,x,y,53)
            new=cap(net,x,y,52)
            at=m.find(old,start)
            assert at>start and m.find(old,at+1)<0 and len(new)==len(old)
            assert m.find(new,start)<0
            m[at:at+len(old)]=new
            print('REDUCE',net,x,y,at)
        m.flush()
        print('TRIAL_SHA256',hashlib.sha256(m).hexdigest())
if __name__=='__main__':trial(*map(Path,sys.argv[1:]))
