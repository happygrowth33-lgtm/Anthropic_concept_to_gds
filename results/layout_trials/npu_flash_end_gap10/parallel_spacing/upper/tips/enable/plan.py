"""Limit BUFx4 edits to sites preserving the V1 footprint on both cell ports.
Repack only the immediately adjoining decoupling cell footprint on the right.
"""
from pathlib import Path
import re,hashlib,json,sys
root=Path(__file__).resolve().parents[4]
sys.path.insert(0,str(root/'postroute/address/clock'))
from sites import cells
if not __debug__:raise ValueError('assertions required')
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def ports(master,pt,key):
    x,y=pt
    # Every coordinate of both LEFs and of the cut is integral in nm.
    return {(i,j) for i in range(x-9,x+9) for j in range(y-9,y+9)
            if any(l<=i<r and b<=j<t for l,b,r,t in master[2][key])}
def propose(lefs,d):
    tech=lefs/'asap7_tech_1x_201209.lef'
    cut=tech.read_text().split('VIA VIA12 Default')[1].split('END VIA12')[0]
    assert re.search(r'LAYER V1 ;\s*RECT -0.009 -0.009 0.009 0.009 ;',cut)
    lib=lefs/'asap7sc7p5t_28_R_1x_220121a.lef'
    sites=json.loads((d/'landing.json').read_text())
    assert sha(lib)==sites['lef_sha256']
    m=cells(lib)
    a,b=[m['BUFx'+k+'_ASAP7_75t_R'] for k in ('2','4')]
    assert (a[0],b[0])==(270,378)
    sz={n:round(float(w)*1000) for n,w in re.findall(r'^MACRO (DECAP\w+)_ASAP7_75t_R\s*.*?SIZE ([0-9.]+) BY',lib.read_text(),re.M|re.S)}
    rows=[]
    audit={}
    for record in sites['buffers']:
        n=record['instance']
        x,y=record['location_nm']
        nbr,kind=record['adjacent_right']
        assert nbr.startswith('FILLER_') and kind.split('_')[0] in ['DECAPx2','DECAPx10']
        width=sz[kind.split('_')[0]]
        parts=['DECAPx6','DECAPx2'] if width==1188 else ['DECAPx1']
        assert sum(sz[k] for k in parts)+b[0]==a[0]+width
        xy=record['existing_via_centres_nm']
        assert len(xy)==2 and all(len(ls)==1 for ls in xy.values())
        safe=True
        info={}
        for k in ('A','Y'):
            pc=xy[k][0]
            u,v=ports(a,pc,k),ports(b,pc,k)
            assert u and v
            info[k]=dict(before_nm2=len(u),after_nm2=len(v),lost_nm2=len(u-v))
            safe &= u<=v
        audit[n]=dict(overlap=info,selected=safe)
        if safe:rows.append([n,x,y,record['orientation'],nbr,kind,width,','.join(parts)])
    assert [r[0] for r in rows]==['_13169_','_13255_','_13262_','_13291_']
    assert [k for k,t in audit.items() if not t['selected']]==['_13257_','_13259_']
    print('Active',len(rows),'protected',len(audit)-len(rows),'total width traded (nm)',108*len(rows))
    (d/'plan.txt').write_text(''.join(' '.join(map(str,r))+'\n' for r in rows))
    (d/'screen.json').write_text(json.dumps(audit,indent=2)+'\n')
if __name__=='__main__':propose(*map(Path,sys.argv[1:]))

