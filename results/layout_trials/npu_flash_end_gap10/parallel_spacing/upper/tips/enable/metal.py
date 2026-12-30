"""Dump the actual merged geometry and top-level net names in the checked windows."""
from pathlib import Path
import sys
import hashlib
import json
from ctypes import c_int32

import mdrc
from check_window import cores

if not __debug__:
    raise ValueError("Assertions required")


def collect(path, out):
    assert mdrc.open_gds(str(path)) == .00025
    assert mdrc.E.gds_top() == b'npu_flash_end'
    with path.open('rb') as f:
        result = dict(gds_sha256=hashlib.file_digest(f,'sha256').hexdigest(), windows=[])
    for x,y,u,v in cores:
        w = tuple(k*4 for k in (x-200,y-200,u+200,v+200))
        entry = {}
        for n, layer in [(18,'V0'), (19,'M1'), (21,'V1'), (20,'M2'), (25,'V2'), (30,'M3')]:
            found = mdrc.Layer(None, mdrc.E.gds_layer(n,0,*w))
            assert found.kind() == mdrc.REGION
            count = mdrc.E.named(n,0,*w,None)
            buf = (c_int32 * (5 * count))()
            mdrc.E.named(n,0,*w,buf)
            shapes = []
            for i in range(count):
                a,b,c,d,idx = buf[5*i:5*i+5]
                shapes.append((a,b,c,d,mdrc.E.name_text(idx).decode()))
            entry[layer] = dict(rectangles=sorted(r[:4] for r in found.read()), named=sorted(shapes))
        result['windows'].append(entry)
        print('LAYERS',len(result['windows']),len(entry['M1']['rectangles']),len(entry['M1']['named']))
    out.write_text(json.dumps(result,separators=(',',':'))+'\n')


if __name__ == '__main__':
    collect(*map(Path,sys.argv[1:]))
