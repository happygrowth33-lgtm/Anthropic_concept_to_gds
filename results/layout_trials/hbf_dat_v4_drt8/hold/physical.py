"""Materialize one independently reversible master substitution in the filled physical views."""
from pathlib import Path
import hashlib
import json
import mmap
import struct
import sys

OLD = b'BUFx2_ASAP7_75t_R'
NEW = b'HB2xp67_ASAP7_75t_R'
INST = b'hold40648'


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def record(tag, data=b''):
    if len(data)%2:
        data+=b'\0'
    return struct.pack('>HH',4+len(data),tag)+data


def reference(master):
    # SREF, SNAME, reflected about the x axis, 0.25 nm DBU, property 1 is the instance name.
    return b''.join([record(0x0a00),record(0x1206,master),record(0x1a01,b'\x80\x00'),
                    record(0x1003,struct.pack('>ii',37962*4,(86670+270)*4)),
                    record(0x2b02,b'\x00\x01'),record(0x2c06,INST),record(0x1100)])


def unit_record(raw):
    k=raw.find(b'\x00\x14\x03\x05',0,512)
    assert k>=0
    return raw[k:k+20]


def master(lib):
    raw=lib.read_bytes()
    offset=raw.index(record(0x0606,NEW))-28
    assert raw[offset:offset+4]==b'\x00\x1c\x05\x02'
    cur=offset
    while True:
        length,tag=struct.unpack_from('>HH',raw,cur)
        assert length>=4 and length%2==0 and cur+length<=len(raw)
        # Only leaf geometry may be borrowed.
        assert tag not in (0x0a00,0x0b00,0x0400)
        cur+=length
        if tag==0x0700:
            break
    return raw[offset:cur],unit_record(raw)


def edit(src,dst,old,new,cell=None):
    assert not dst.exists()
    with src.open('rb') as fi, mmap.mmap(fi.fileno(),0,access=mmap.ACCESS_READ) as raw:
        start=raw.find(old)
        assert start>=0 and raw.find(old,start+len(old))<0 and raw.find(new)<0
        end=len(raw)
        if cell:
            addition,units=cell
            assert unit_record(raw)==units and raw.find(record(0x0606,NEW))<0
            assert raw[-4:]==record(0x0400)
            end-=4
        with dst.open('xb') as out:
            out.write(memoryview(raw)[:start])
            out.write(new)
            out.write(memoryview(raw)[start+len(old):end])
            if cell:
                out.write(addition)
                out.write(record(0x0400))
    # Invert the patch and compare the entire file's digest.
    h=hashlib.sha256()
    with dst.open('rb') as f, mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ) as raw:
        assert raw[start:start+len(new)]==new and raw.find(old)<0
        h.update(memoryview(raw)[:start])
        h.update(old)
        end=len(raw)
        if cell:
            end-=len(addition)+4
            assert raw[end:]==addition+record(0x0400)
        h.update(memoryview(raw)[start+len(new):end])
        if cell:
            h.update(record(0x0400))
    assert h.hexdigest()==sha(src)
    return dict(offset=start,original=sha(src),trial=sha(dst),inverse_identical=True)


def build(gds,lib,filled,logic,receipt,output):
    geometry=json.loads((receipt/'geometry.json').read_text())
    fill=json.loads((receipt/'fill.json').read_text())
    assert sha(gds)==geometry['gds_sha256'] and sha(filled)==geometry['def_sha256']==fill['filled_def']
    assert sha(logic)==fill['logic'] and geometry['component_masters'][OLD.decode()]==3369
    assert NEW.decode() not in geometry['component_masters']
    assert output.is_dir()
    cell=master(lib)
    result=dict(instance=INST.decode(),base_master=OLD.decode(),trial_master=NEW.decode(),
                from_platform=sha(lib),cell_sha256=hashlib.sha256(cell[0]).hexdigest(),approved=False,
                scope='Different one-cell trial. All edits can be inverted to reproduce the baseline stream, DEF and logic byte for byte.')
    result['gds']=edit(gds,output/'hold.gds',reference(OLD),reference(NEW),cell)
    target=b'    - '+INST+b' '+OLD+b' + SOURCE TIMING + PLACED ( 37962 86670 ) FS ;'
    result['def']=edit(filled,output/'hold.def',target,target.replace(OLD,NEW))
    result['logic']=edit(logic,output/'hold.v',OLD+b' '+INST+b' (.A(_000496_),',NEW+b' '+INST+b' (.A(_000496_),')
    (output/'physical.json').write_text(json.dumps(result,indent=2)+'\n')
    print('HOLD_PHYSICAL',result['gds']['trial'])


if __name__=='__main__':
    build(*map(Path,sys.argv[1:]))
