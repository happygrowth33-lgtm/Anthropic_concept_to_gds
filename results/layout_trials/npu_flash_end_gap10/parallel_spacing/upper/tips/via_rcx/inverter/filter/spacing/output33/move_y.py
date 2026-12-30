"""Apply mirrored VIA12 shifts to AOI and OAI outputs in a new stream or DEF."""
from pathlib import Path
import json
import mmap
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[5]/"via_array"))
from center import digest,via,netpath,defvia,defpath

if not __debug__:
    raise RuntimeError('Assertions required')


def edits(net,site,fmt):
    x,y=site['center_nm']
    u=site['opposite_nm']
    assert site["dx_nm"] in (-18,18)
    tx=x+site["dx_nm"]
    # Net _04939_ terminates at a second VIA12 rather than an M3 track.
    if net=='_04939_':
        assert (x,y,u)==(602901,1328085,602559)
    else:assert abs(x-u)%36==0
    assert tx!=u and (x==u or (tx-u)*(x-u)>0)
    assert (x==u)==site['stacked']==bool(site['rect'])
    if fmt=='gds':
        old,new=via(x,y),via(tx,y)
        if x==u:
            # Preserve the other via. The 18 nm strap joins the two
            # M2 enclosures while preserving the original stack endpoint.
            return [(old,new+netpath(net,tx,y,u))]
        return [(old,new),(netpath(net,x,y,u),netpath(net,tx,y,u))]
    assert fmt=='def'
    old,new=defvia(x,y),defvia(tx,y)
    if x==u:
        return [(old,defpath(tx,y,u)+b'\n      NEW '+new)]
    return [(old,new),(defpath(x,y,u),defpath(tx,y,u))]


def apply(source,target,sites):
    mode=source.suffix[1:]
    assert mode==target.suffix[1:] and len(sites)>0
    with source.open('rb') as f,mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ) as raw:
        start=raw.rfind(b'\x06\x06npu_flash_end\0') if mode=='gds' else raw.find(b'\nNETS 29430 ')
        assert start>0
        replacements=[]
        for net,s in sites.items():
            for i,(a,b) in enumerate(edits(net,s,mode)):
                at=raw.find(a,start)
                assert at>start and raw.find(a,at+1)<0,(net,i,a)
                assert raw.find(b,start)<0,(net,i,b)
                if mode=='def':
                    head=raw.rfind(b'\n    - ',start,at)
                    assert raw[head:head+len(net)+8]==b'\n    - '+net.encode()+b' '
                    assert b'( '+s['instance'].encode()+b' Y )' in raw[head:at]
                replacements.append((at,a,b,net))
        with target.open('xb') as out:
            pos=0
            for at,a,b,net in sorted(replacements):
                assert at>=pos  # Adjacent GDS references can be back to back.
                out.write(memoryview(raw)[pos:at])
                out.write(b)
                pos=at+len(a)
            out.write(memoryview(raw)[pos:])
    return dict(before=digest(source),after=digest(target),sites=len(sites),
                changes=[[k,net,a.hex(),b.hex()] for k,a,b,net in sorted(replacements)])


if __name__=='__main__':
    index,source,target=map(Path,sys.argv[1:4])
    selected=json.loads(index.read_text())
    result=apply(source,target,selected)
    target.with_suffix(target.suffix+'.edits.json').write_text(json.dumps(result,indent=1)+'\n')
    print(result['sites'],target.name,len(result['changes']),result['after'])
