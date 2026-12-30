"""Isolate the effect of adding rst3 over its entire vertical footprint and halo."""
import sys,json,hashlib,os
from pathlib import Path
import drc_asap7 as deck
import mdrc
if not __debug__:raise RuntimeError()
def sha(p):
    with Path(p).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def run(tag,layout,d,ref,proof):
    info=json.loads(Path(proof).read_text());source=json.loads(Path(ref).read_text())
    d=Path(d)
    assert sha(layout)==info[dict(spine='spine',merged='sha256',parent='source')[tag]]
    assert source['macros']==os.getenv('MACROS','')=='' and source['db_window']==deck.WINDOW==30 and source['halo']==deck.MARGIN==2
    code={}
    for p in map(Path,[deck.__file__,mdrc.__file__,mdrc.DECK,Path(mdrc.__file__).with_name('drc_own.py'),mdrc.E._name]):
        code[p.name]=sha(p);assert code[p.name]==source['code'][p.name]
    deck.start(layout)
    assert deck.DBU==.00025 and not deck.PLACES
    rules=None;counts=[];digest=[];n=0
    for i in range(220):
        box=(-8000,-8000+26395456*i//220,28736,-8000+26395456*(i+1)//220)
        assert 0<box[3]-box[1]<=120000 and (i!=219 or box[3]==(6594864+2000)*4)
        hits,names,area,upper=deck.window(box)
        keys=sorted(k for k in names if not k.startswith('ACTIVE.LUP'))
        if rules is None:rules=keys
        assert len(keys)==265 and keys==rules and not upper and len(area)==9
        blob=json.dumps([box,hits,area],separators=(',',':')).encode()
        f=d/f'{i}.json'
        f.write_bytes(blob)
        digest.append(sha(f));n+=len(hits);counts.append(len(hits))
        if i%10==0 or i==219:print('COLUMN',tag,i+1,n,flush=True)
    record=dict(gds=sha(layout),tag=tag,windows=220,halo_nm=2000,dbu_nm=.25,rules=rules,markers=n,counts=counts,
                hashes=digest,code=code,full_drc=False,approved=False,latchup=False)
    (d/'checks.json').write_text(json.dumps(record,indent=2)+'\n')
    print('COLUMN_CHECKED',tag,220,n,flush=True)
if __name__=='__main__':run(*sys.argv[1:])
