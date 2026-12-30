"""Extract GDS metal and contact rectangles around every new contact."""
import hashlib
import json
from pathlib import Path
import sys
import ctypes as ct
import mdrc
if not __debug__:
    raise RuntimeError('Assertions required')


def inspect(gds,table,out):
    assert mdrc.open_gds(str(gds))==0.00025
    assert mdrc.E.gds_top()==b'npu_flash_end'
    changed=json.loads(table.read_text())
    changed['_07713_']=dict(instance='_10761_',center_nm=[579141,1311345],opposite_nm=579321,orient='FS',stacked=False)
    result={}
    for net,site in changed.items():
        x,y=site['center_nm']
        u=site['opposite_nm']
        # Include the entire changed M2 segment and its other endpoint.
        box=tuple(4*v for v in (min(x,u)-100,y-80,max(x,u)+100,y+80))
        small=tuple(4*v for v in (x-105,y-105,x+105,y+105))
        info={}
        for layer,label in [(19,'M1'),(21,'V1'),(20,'M2'),(25,'V2')]:
            w=small if label in ('M1','V1') else box
            r=mdrc.Layer(None,mdrc.E.gds_layer(layer,0,*w))
            assert r.kind()==mdrc.REGION
            info[label]=sorted(s[:4] for s in r.read())
        count=mdrc.E.named(20,0,*box,None)
        buf=(ct.c_int32*(count*5))()
        mdrc.E.named(20,0,*box,buf)
        info['named']=[list(buf[5*k:5*k+4]) for k in range(count) if mdrc.E.name_text(buf[5*k+4]).decode()==net]
        result[net]=info
    assert len(result)==53
    with gds.open('rb') as f:
        out.write_text(json.dumps(dict(sha256=hashlib.file_digest(f,'sha256').hexdigest(),samples=result))+'\n')
    print('CONTACTS',len(result))


if __name__=='__main__':
    inspect(*map(Path,sys.argv[1:]))
