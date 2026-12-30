"""Shift the 96 nm M6 bridge and both M5/M6 vias of r_pl_data[90] one M6 track."""
from collections import Counter
import struct
if not __debug__: raise RuntimeError('checks required')
def shift(data, reverse=False):
    source,target=(1344656,1344592) if reverse else (1344592,1344656)
    edits=[]
    shapes=Counter()
    for x in (127596,127692):
        pair=lambda y:struct.pack('>ii',4*x,4*y)
        old,new=pair(source),pair(target)
        assert data.count(old)==3 and data.count(new)==0
        pos=0
        while True:
            pos=data.find(old,pos)
            if pos<0: break
            start=data.rfind(bytes.fromhex('00041100'),0,pos)+4
            end=data.find(bytes.fromhex('00041100'),pos)+4
            element=data[start:end]
            if element.startswith(bytes.fromhex('00040a00000e1206')+b'VIA_VIA56\x00'):
                assert len(element)==34 and pos-start==22
                kind='via56'
            else:
                assert element.startswith(bytes.fromhex('0004090000060d02'))
                assert b'r_pl_data[90]\x00' in element
                assert element[9] in (50,60)
                kind=f'M{element[9]//10}'
            shapes[x,kind]+=1
            edits.append(pos+4)
            pos+=8
    assert all(shapes[x,k]==1 for x in (127596,127692) for k in ('via56','M5','M6'))
    out=bytearray(data)
    for off in edits: struct.pack_into('>i',out,off,4*target)
    return out,sorted(edits)
