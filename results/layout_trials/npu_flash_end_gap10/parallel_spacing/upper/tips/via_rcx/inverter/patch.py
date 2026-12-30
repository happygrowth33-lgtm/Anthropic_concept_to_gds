"""Create a separate matched GDS, DEF and gate netlist from the V53 layout."""
from pathlib import Path
import gzip
import json
import mmap
import re
import struct
import sys
from choose import digest,gate,strong,short,long

if not __debug__:
    raise RuntimeError('Enable assertions')


def record(tag,payload=b''):
    return struct.pack('>HH',len(payload)+4,tag)+payload


def text(tag,name):
    body=name.encode()
    return record(tag,body+b'\x00'*(len(body)%2))


def reference(item):
    if not item:
        return b''
    name,cell,x,y,o=item
    assert o in ('N','FS')
    flip=record(0x1a01,b'\x80\0') if o=='FS' else b''
    coords=struct.pack('>ii',4*x,4*(y+270*(o=='FS')))
    return (record(0x0a00)+text(0x1206,cell)+flip+record(0x1003,coords)
            +record(0x2b02,b'\0\x01')+text(0x2c06,name)+record(0x1100))


def locate(path,targets):
    offsets={}
    with path.open('rb') as f,mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ) as mm:
        first=mm.rfind(text(0x606,'npu_flash_end'))
        assert first>0
        for master in [gate,strong,short,long]:
            assert mm.find(text(0x606,master),0,first)>0,master
        pattern=re.compile(b'\x00\x06[+]\x02\x00\x01..\x2c\x06(_[0-9]+_|FILLER_[0-9]+_[0-9]+)\x00?\x00\x04\x11\x00',re.S)
        for m in pattern.finditer(mm,first):
            name=m[1].decode()
            if name not in targets:continue
            assert name not in offsets and targets[name] is not None,name
            b=reference(targets[name])
            pos=m.end()-len(b)
            assert mm[pos:m.end()]==b,name
            offsets[name]=pos
    assert set(offsets)=={n for n,t in targets.items() if t},list(targets.keys()-offsets.keys())[:4]
    return offsets


def apply(src,dst,edits):
    assert not dst.exists()
    with src.open('rb') as i,dst.open('xb') as o:
        for pos,old,new in edits:
            assert i.tell()<=pos
            while i.tell()<pos:
                chunk=i.read(min(pos-i.tell(),1024*1024))
                assert chunk
                o.write(chunk)
            assert i.read(len(old))==old
            o.write(new)
        while chunk:=i.read(1024*1024):
            o.write(chunk)


def render_gds(src,dst,old,new):
    offsets=locate(src,old)
    changes=sorted((pos,reference(old[name]),reference(new[name])) for name,pos in offsets.items())
    apply(src,dst,changes)
    after=locate(dst,new)
    assert len(after)==len(old)-41
    return changes


def defline(entry):
    if not entry:return b''
    name,cell,x,y,o=entry
    dist=' + SOURCE DIST' if cell in (short,long) else ''
    return f'    - {name} {cell}{dist} + PLACED ( {x} {y} ) {o} ;\n'.encode()


def render_def(src,dst,old,new):
    edits=[]
    with src.open('rb') as f:
        position=0
        found=set()
        for line in f:
            if line==b'COMPONENTS 358802 ;\n':
                edits.append((position,line,b'COMPONENTS 358761 ;\n'))
            elif line.startswith(b'    - '):
                name=line.split(maxsplit=2)[1].decode()
                if name in old:
                    assert name not in found and defline(old[name])==line,name
                    edits.append((position,line,defline(new[name])))
                    found.add(name)
            elif line.startswith(b'END COMPONENTS'):break
            position+=len(line)
        assert found==old.keys() and len(edits)==len(found)+1
    apply(src,dst,edits)
    return edits


def netlist(src,dst,sites):
    base=src.read_bytes()
    edits=[]
    for name,info in sites.items():
        first=(' '+gate+' '+name+' (.A(').encode()
        assert base.count(first)==1
        pos=base.index(first)
        assert ('.Y('+info['net']+'));').encode() in base[pos:pos+150].split(b';')[0]+b';'
        edits.append((pos+1,gate.encode(),strong.encode()))
    edits.sort()
    apply(src,dst,edits)
    return edits


def proof(libdir):
    checks={}
    for corner in ('TT','FF','SS'):
        path=libdir/f'asap7sc7p5t_INVBUF_RVT_{corner}_nldm_220122.lib.gz'
        with gzip.open(path,'rt') as f:
            raw=f.read()
        functions={}
        for master in [gate,strong]:
            body=raw.split('  cell ('+master+') {')[1].split('  cell (')[0]
            assert re.findall(r'^\s+function : "([^"]+)";',body,re.M)==['!A']
            assert 'pin (A)' in body and 'pin (Y)' in body
            functions[master]='!A'
        checks[corner]=dict(sha256=digest(path),functions=functions)
    return checks


def run(base,db,libdir,plan,dest):
    data=json.loads(plan.read_text())
    sites=data['sites']
    assert len(sites)==129
    assert digest(base/'6_final.def')==data['parent_def']
    truth=proof(libdir)
    old,new={},{}
    for name,row in sites.items():
        for a,b in [('old','new'),('spacer','remain')]:
            key=row[a][0]
            assert key not in old
            old[key]=row[a]
            new[key]=row[b]
    report=dict(approved=False,full_drc=False,ir=False,timing=False,connectivity=False,
                functions=truth,plan_sha256=digest(plan),edits={})
    for ext,source,expected in [
        ('def',base,data['parent_def']),
        ('v',db,'23e0ac6a1ccb79e2b0093f9ef25d1b4a99a4d3eddfc0775c5ba4475b5e68d87f'),
        ('gds',base,'81daa2f28562db3a42ca8b1ada9708c707cb178b7474369faaed983b85a66908')]:
        a=source/('6_final.'+ext)
        assert digest(a)==expected
        b=dest/a.name
        if ext=='gds':changes=render_gds(a,b,old,new)
        if ext=='def':changes=render_def(a,b,old,new)
        if ext=='v':changes=netlist(a,b,sites)
        report['edits'][ext]=dict(before=expected,after=digest(b),bytes=b.stat().st_size,
            records=[[pos,pre.hex(),post.hex()] for pos,pre,post in changes])
        print('RENDER',ext,len(changes),digest(b),flush=True)
    (dest/'edits.json').write_text(json.dumps(report,indent=1)+'\n')


if __name__=='__main__':run(*map(Path,sys.argv[1:]))
