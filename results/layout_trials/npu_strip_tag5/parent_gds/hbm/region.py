"""Use identical windows and the unmodified project deck on three full input streams."""
import hashlib,json,os,sys
from pathlib import Path
import drc_asap7 as deck
import mdrc
if not __debug__:raise RuntimeError('checks required')
def sha(p):
    with Path(p).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def run(tag,layout,folder,reference,proof):
    d=Path(folder)
    ref=json.loads(Path(reference).read_text())
    gds=json.loads(Path(proof).read_text())
    assert ref['macros']==os.getenv('MACROS','')=='' and ref['gds']==gds['source']
    assert ref['halo']==deck.MARGIN==2 and ref['db_window']==deck.WINDOW==30
    code={}
    for p in map(Path,[deck.__file__,mdrc.__file__,mdrc.DECK,Path(mdrc.__file__).with_name('drc_own.py'),mdrc.E._name]):
        code[p.name]=sha(p);assert code[p.name]==ref['code'][p.name]
    digest=sha(layout)
    assert digest==gds[dict(merged='sha256',child='hbm',parent='source')[tag]]
    dx=0 if tag=='child' else 5184*4
    deck.start(str(layout))
    assert deck.DBU==0.00025 and not deck.PLACES
    print('LOADED',tag,digest,flush=True)
    xs=[dx-8000+990592*i//9 for i in range(10)]
    ys=[-8000+275200*i//3 for i in range(4)]
    assert xs[-1]==dx+(243648+2000)*4 and ys[-1]==(64800+2000)*4
    order=[];keys=None
    for i in range(9):
        for j in range(3):
            box=(xs[i],ys[j],xs[i+1],ys[j+1])
            hits,names,area,upper=deck.window(box)
            rules=sorted(k for k in names if not k.startswith('ACTIVE.LUP'))
            if keys is None:keys=rules
            assert keys==rules and len(keys)==265 and not upper and len(area)==9 and min(area)>=0
            f=d/f'{i}-{j}.json'
            f.write_text(json.dumps(dict(bbox=box,markers=hits,areas=area),separators=(',',':'))+'\n')
            order.append([f.name,sha(f)])
            print(tag,len(order),i,j,len(hits),sum(area),flush=True)
    info=dict(tag=tag,full_drc=False,latchup=False,approved=False,rules=keys,code=code,
              input_sha256=digest,offset_dbu=dx,halo_nm=2000,dbu_nm=0.25,order=order)
    (d/'checks.json').write_text(json.dumps(info,indent=1)+'\n')
    print('REGION_CHECKED',tag,len(order),flush=True)
if __name__=='__main__':run(*sys.argv[1:])
