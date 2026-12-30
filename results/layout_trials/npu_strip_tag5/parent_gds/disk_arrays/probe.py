"""Check the original checkpoint keys and recompute selected windows independently."""
import sys,json,os,gzip,hashlib,time
from pathlib import Path
from resumable import sha,encode,deck,mdrc
if not __debug__: raise RuntimeError()
def setup():
    path=Path('/tmp/previous')
    meta=path/'inputs.json'
    conf=json.loads(meta.read_text())
    stamp=sha(meta)
    paths=[Path('/tmp/resumable.py'),Path(deck.__file__),Path(mdrc.__file__),Path('/proj/flow/libmdrc.so'),
           Path(mdrc.DECK),Path(mdrc.__file__).with_name('drc_own.py')]
    assert conf['code']=={p.name:sha(p) for p in paths}
    assert conf['gds']==sha('/tmp/6_final.gds') and conf['macros']==os.environ['MACROS']
    assert conf['db_window']==deck.WINDOW and conf['halo']==deck.MARGIN
    assert Path(mdrc.E._name)==Path('/tmp/disk/libmdrc.so')
    print('CHECKED_ORIGINAL',stamp,'NEW_LIB',sha(mdrc.E._name))
    return stamp
def original(i,j,stamp):
    f=Path('/tmp/previous')/f'{i:06}.gz'
    obj=json.loads(gzip.decompress(f.read_bytes()))
    assert obj['key']==hashlib.sha256(encode([stamp,i,j])).hexdigest()
    val=obj['result']
    assert obj['sha']==hashlib.sha256(encode(val)).hexdigest()
    return val
def probe():
    stamp=setup()
    deck.start('/tmp/6_final.gds')
    box=mdrc.extent()
    def cut(a,b):
        n=max(1,round((b-a)*deck.DBU/deck.WINDOW))
        return [a+(b-a)*i//n for i in range(n)]+[b+1]
    xs,ys=cut(box[0],box[2]),cut(box[1],box[3])
    jobs=['latchup']+[(a,b,c,d) for b,d in zip(ys,ys[1:]) for a,c in zip(xs,xs[1:])]
    assert len(jobs)==991
    print('EXTENT',box,len(jobs))
    for i in map(int,sys.argv[1:]):
        prior=original(i,jobs[i],stamp)
        value=deck.one(jobs[i])
        assert encode(value)==encode(prior),i
        print('MATCH',i,hashlib.sha256(encode(value)).hexdigest(),flush=True)
if __name__=='__main__':probe()
