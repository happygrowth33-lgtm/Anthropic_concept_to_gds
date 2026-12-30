"""Unmodified project deck on matching 0.25 nm cores at the two actual channel boundaries."""
import json,hashlib,sys,os
from pathlib import Path
import drc_asap7 as deck
import mdrc
if not __debug__:raise RuntimeError('checks required')
def sha(f):
    with Path(f).open('rb') as fp:return hashlib.file_digest(fp,'sha256').hexdigest()
def run(tag,layout,scope,manifest,folder):
    source=json.loads(Path(scope).read_text())
    reference=json.loads(Path(manifest).read_text())
    assert reference['macros']==os.getenv('MACROS','')==''
    assert reference['halo']==deck.MARGIN==2 and reference['db_window']==deck.WINDOW==30
    code={}
    for p in map(Path,[deck.__file__,mdrc.__file__,mdrc.DECK,Path(mdrc.__file__).with_name('drc_own.py'),mdrc.E._name]):
        code[p.name]=sha(p);assert code[p.name]==reference['code'][p.name],p
    digest=sha(layout)
    assert digest==(reference['gds'] if tag=='parent' else source[tag])
    assert source['offset_nm']==6598848 and source['whole_elements']
    deck.start(str(layout))
    assert deck.DBU==0.00025 and not deck.PLACES
    offset=0 if tag=='isolated' else 6598848*4
    folder=Path(folder)
    xs=[(649728*4*i)//22 for i in range(23)]
    xs[-1]+=1
    print('LOADED',tag,digest,len(deck.LAYERS),flush=True)
    order=[];keys=None
    for label,lo,hi in [('seam',-3600,3200),('north',1341400,1346545)]:
        assert hi+2000<5500 or lo-2000>1339000
        for i in range(22):
            box=(xs[i],lo*4+offset,xs[i+1],hi*4+offset)
            hits,names,area,upper=deck.window(box)
            rules=sorted(k for k in names if not k.startswith('ACTIVE.LUP'))
            if keys is None:keys=rules
            assert keys==rules and len(keys)==265 and not upper and len(area)==9 and min(area)>=0
            row=dict(label=label,index=i,bbox=list(box),markers=hits,areas=area)
            file=folder/f'{label}-{i:02d}.json'
            tmp=file.with_suffix('.part')
            tmp.write_text(json.dumps(row,separators=(',',':'))+'\n')
            tmp.replace(file)
            order.append([file.name,sha(file)])
            print(tag,label,i,len(hits),sum(area),flush=True)
    info=dict(tag=tag,crop=True,full_drc=False,latchup=False,approved=False,rules=keys,code=code,
              input_sha256=digest,offset_dbu=offset,halo_nm=2000,dbu_nm=0.25,order=order)
    (folder/'checks.json').write_text(json.dumps(info,indent=1)+'\n')
    print('BANDS_CHECKED',tag,len(order),flush=True)
if __name__=='__main__':run(*sys.argv[1:])
