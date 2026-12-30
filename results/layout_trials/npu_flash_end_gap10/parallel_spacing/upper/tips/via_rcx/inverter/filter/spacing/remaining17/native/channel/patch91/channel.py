"""Stream only the validated R4 body into the R3 parent and check the inverse edit."""
from pathlib import Path
import hashlib,json,sys,struct,gzip
if not __debug__:raise RuntimeError()
def sha(p):
    with p.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()
def streams(base,flash,report):
    original=base/'npu_channel_r3_trial.gds'
    assert original.stat().st_size==415713308 and flash.stat().st_size==396324646
    edits=sorted(report['edits'])
    n=0
    old_hash=hashlib.sha256()
    new_hash=hashlib.sha256()
    with original.open('rb') as old,flash.open('rb') as new:
        head=old.read(62)
        other=new.read(62)
        assert head[:10]==other[:10] and head[34:]==other[34:]
        old_hash.update(head);new_hash.update(other)
        yield head
        n=62
        while n<flash.stat().st_size-4:
            size=min(1048576,flash.stat().st_size-4-n)
            piece=new.read(size)
            back=bytearray(piece)
            for pos in edits:
                if n<=pos<n+size:
                    assert struct.unpack_from('>i',piece,pos-n)[0]==1344656*4
                    struct.pack_into('>i',back,pos-n,1344592*4)
            assert len(piece)==size and old.read(size)==back
            old_hash.update(back);new_hash.update(piece)
            yield piece
            n+=size
        tail=old.read()
        old_hash.update(tail)
        assert new.read()==tail[-4:]==bytes.fromhex('00040400')
        new_hash.update(tail[-4:])
        name=b'npu_channel_r3_trial'
        assert tail.count(name)==1 and tail[tail.index(name)-2:tail.index(name)]==b'\x06\x06'
        assert old_hash.hexdigest()==json.loads((base/'joined.json').read_text())['sha256']
        assert new_hash.hexdigest()==report['layout']
        yield tail.replace(name,b'npu_channel_r4_trial')
def run(mode,base,loc,compressed,dest):
    original=json.loads((base/'joined.json').read_text())
    proof=json.loads((loc/'r4.json').read_text())
    assert proof['source']==original['source_flash'] and len(proof['edits'])==6
    assert proof['layout']=='bfd8e07701a3954c8c73a59f1a1883a28dabdc4b4afe05a205bcf2c713ea85c7'
    chunks=streams(base,loc/'6_final.gds',proof)
    assert mode in ('write','verify')
    if mode=='write':
        for t in chunks: sys.stdout.buffer.write(t)
        return
    h=hashlib.sha256()
    with gzip.open(compressed,'rb') as f:
        for t in chunks:
            assert f.read(len(t))==t
            h.update(t)
        assert not f.read()
    info={k:original[k] for k in ['cells','records','size_bytes','array_records','strip_outlines','external_sram_instances','V8_locations','full_drc','approved']}
    info.update(top='npu_channel_r4_trial',sha256=h.hexdigest(),gzip_sha256=sha(compressed),source_flash=proof['layout'],
        previous=original['sha256'],changed_signal=proof['net'],changed_y_coordinates=proof['edits'],
        parent_geometry_changed=False,top_renamed=True,all_other_bytes_verified=True)
    dest.write_text(json.dumps(info,indent=2)+'\n')
    print('STREAM_CHECKED',info['sha256'],info['gzip_sha256'])
if __name__=='__main__':run(sys.argv[1],*map(Path,sys.argv[2:]))
