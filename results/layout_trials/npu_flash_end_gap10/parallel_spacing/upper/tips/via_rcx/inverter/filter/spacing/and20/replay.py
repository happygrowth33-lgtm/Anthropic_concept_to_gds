"""Reproduce a new pair of GDS/DEF files from the distributed I126 physical archive.

Run with two arguments, the unpacked I126 folder and a NEW output directory.
Within the work tree the verification path can compare against existing files
without allocating another full copy.
"""
from pathlib import Path
import hashlib,json,sys,shutil
from contextlib import ExitStack
if not __debug__:raise RuntimeError('Enable Python checks')
def digest(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def apply(patch,source,target,check=False):
    edits=json.loads(patch.read_text())
    before,after=hashlib.sha256(),hashlib.sha256()
    assert len(edits['changes'])==32 and edits['sites']==len({e[1] for e in edits['changes']})==20
    with ExitStack() as manager:
        f=manager.enter_context(source.open('rb'))
        g=manager.enter_context(target.open('rb' if check else 'xb'))
        def send(a,b):
            before.update(a)
            after.update(b)
            if check:
                if g.read(len(b))!=b:raise ValueError(f'Output mismatch near offset {g.tell()}')
            else:g.write(b)
        def copy(n):
            if n<0:raise ValueError('Overlapping records')
            while n:
                v=f.read(min(262144,n))
                if not v:raise EOFError('Short base file')
                send(v,v)
                n-=len(v)
        for offset,net,a,b in edits['changes']:
            del net
            copy(offset-f.tell())
            old,new=bytes.fromhex(a),bytes.fromhex(b)
            if f.read(len(old))!=old:raise ValueError(f'Unexpected I126 bytes at {offset}')
            send(old,new)
        copy(source.stat().st_size-f.tell())
        assert f.read(1)==b''
        if check:assert g.read(1)==b''
    assert edits['before']==before.hexdigest() and edits['after']==after.hexdigest()
    return dict(parent=before.hexdigest(),trial=after.hexdigest(),edits=len(edits['changes']),bytes=target.stat().st_size)
def build(patches,src,out,check=False):
    verb='6_final' if check else 'npu_flash_end'
    read=json.loads((patches/'files.json').read_text())
    assert read['source_layout']=='00aa9fada5fa2697' and read['scope']=='AND3 x20 trial'
    for ext in ('v','gds','def'):
        if digest(src/(verb+'.'+ext))!=read['source'][ext]:raise ValueError('Expected the unpacked I126 archive')
    if not check:
        if out.exists():raise FileExistsError('Choose a new directory')
        out.mkdir()
    for ext in ('gds','def'):
        n=verb+'.'+ext
        receipt=apply(patches/(ext+'.json'),src/n,out/n,check)
        assert receipt['trial']==read['output'][ext]
        print(ext,receipt['edits'],receipt['trial'])
    n=verb+'.v'
    if not check:shutil.copyfile(src/n,out/n)
    assert digest(out/n)==read['source']['v']==read['output']['v']
    print('Gate netlist unchanged')
if __name__=='__main__':
    if len(sys.argv)!=3:raise SystemExit('python3 replay.py I126_DIRECTORY NEW_DIRECTORY')
    build(Path(__file__).resolve().parent/'patch',*map(Path,sys.argv[1:]))
