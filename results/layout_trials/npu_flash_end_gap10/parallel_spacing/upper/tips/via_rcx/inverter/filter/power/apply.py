"""Reproduce a selected physical trial from a verified V53-I126 delivery, without altering the input."""
from pathlib import Path
from contextlib import ExitStack
import hashlib,json,shutil,sys
if not __debug__:raise RuntimeError("Enable Python assertions")
def sha(p):
 with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def select(data,variant):
 assert variant in ('AND27','POWER','AND27_POWER')
 use=[]
 for offset,group,net,old,new in data['changes']:
    if group not in variant.split('_'):continue
    use.append((offset,group,net,bytes.fromhex(old),bytes.fromhex(new)))
 assert len(use)=={'AND27':45,'POWER':272,'AND27_POWER':317}[variant]
 return use
def transfer(data,variant,source,target=None,verify=False):
 h=hashlib.sha256();j=hashlib.sha256();changed=0
 with ExitStack() as stack:
    f=stack.enter_context(source.open('rb'))
    if target is not None:g=stack.enter_context(target.open('rb' if verify else 'xb'))
    def write(a,b):
        h.update(a);j.update(b)
        if target is not None:
            if verify:assert g.read(len(b))==b
            else:g.write(b)
    def skip(n):
        if n<0:raise ValueError('Edits overlap')
        while n:
            t=f.read(min(n,131072))
            if not t:raise EOFError()
            write(t,t);n-=len(t)
    for offset,group,net,a,b in select(data,variant):
        skip(offset-f.tell())
        assert a!=b and (group!='POWER' or len(a)==len(b))
        if f.read(len(a))!=a:raise ValueError(f'Unexpected source bytes at {offset} for {net}')
        write(a,b);changed+=len(b)-len(a)
    skip(source.stat().st_size-f.tell())
    assert not f.read(1)
    if target is not None and verify:assert not g.read(1)
 assert h.hexdigest()==data['source_sha256']
 record=dict(sha256=j.hexdigest(),size_bytes=source.stat().st_size+changed,edits=len(select(data,variant)))
 if 'variants' in data:assert record==data['variants'][variant]
 return record
def replay(directory,base,target,variant,prefix='npu_flash_end',verify=False):
 manifest=json.loads((directory/'manifest.json').read_text())
 if variant not in manifest['trials']:raise ValueError('Unknown trial')
 files={k:base/(prefix+'.'+k) for k in ('def','gds','v')}
 for ext,path in files.items():
    if sha(path)!=manifest['source'][ext]:raise ValueError(f'Use the V53-I126 archive. Incorrect {path.name}')
 if not verify:target.mkdir()
 for ext in ('def','gds'):
    path=directory/(ext+'.json')
    assert sha(path)==manifest['patch'][ext]
    data=json.loads(path.read_text())
    assert data['source_sha256']==manifest['source'][ext]
    out=target/files[ext].name
    r=transfer(data,variant,files[ext],out,verify)
    assert r==manifest['trials'][variant][ext] and sha(out)==r['sha256']
    print(variant,ext,r,flush=True)
 v=target/files['v'].name
 if not verify:shutil.copyfile(files['v'],v)
 assert sha(v)==manifest['source']['v']==manifest['trials'][variant]['v']['sha256']
if __name__=='__main__':
 if len(sys.argv)!=4:raise SystemExit('python3 apply.py I126_DIRECTORY NEW_DIRECTORY AND27_POWER')
 replay(Path(__file__).resolve().parent/'patch',Path(sys.argv[1]),Path(sys.argv[2]),sys.argv[3])
