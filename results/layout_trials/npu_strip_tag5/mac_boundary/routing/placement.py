"""Independent rectangular placement and site check of the routed MAC input.
Export names and geometry with input.tcl. Use normal Python with assertions.
The full OpenROAD check is a separate prerequisite in detail.tcl.
"""
from pathlib import Path
from collections import Counter,defaultdict
import hashlib
import json
import sys

if not __debug__:
    raise SystemExit('assertions required')

def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()

def load(folder):
    rows={}
    for line in (folder/'rows.tsv').read_text().splitlines():
        name,x,y,orient,n,pitch=line.split()
        x,y,n,pitch=map(int,(x,y,n,pitch))
        assert pitch==54 and y not in rows and orient in {'R0','MX'}
        rows[y]=(x,x+pitch*n,orient)
    cells={}
    for line in (folder/'cells.tsv').read_text().splitlines():
        name,master,x,y,r,t,orient,state=line.split()
        assert name not in cells
        cells[name]=(master,*map(int,(x,y,r,t)),orient,state)
    return rows,cells

def check(rows,cells):
    bins=defaultdict(list)
    macros=[]
    counts=Counter()
    for name,(master,x,y,r,t,orient,state) in cells.items():
        assert 540<=x<r<=398196 and 540<=y<t<=3010770,('bounds',name)
        assert state in ('PLACED','LOCKED'),('unplaced',name)
        if master=='pe_group_fp4':
            assert (state,orient,r-x,t-y)==('LOCKED','R0',389232,743040)
            macros.append((x,y,r,t,name))
            continue
        assert y in rows and t-y==270,('row',name)
        lo,hi,rot=rows[y]
        assert lo<=x and r<=hi and (x-lo)%54==0 and (r-x)%54==0,('site',name)
        assert orient in {'R0':('R0','MY'),'MX':('MX','R180')}[rot],('orientation',name)
        bins[y].append((x,r,name))
        counts[state]+=1
    boxes=list(sorted(macros))
    for k,(x,y,r,t,name) in enumerate(boxes):
        for l,b,h,u,other in boxes[:k]:
            assert r<=l or x>=h or t<=b or y>=u,('PE overlap',name,other)
    for y,items in bins.items():
        assert y>=540 and (y-540)%270==0
        end=0
        for x,r,name in sorted(items):
            assert end<=x,('cell overlap',name)
            end=r
            for l,b,h,u,other in boxes:
                assert y+270<=b or y>=u or x>=h or r<=l,('PE overlap',name,other)
    assert len(macros)==4 and len(rows)==11149 and len(cells)==56129
    assert counts=={'LOCKED':23238,'PLACED':32887}
    return dict(rows=len(rows),occupied_rows=len(bins),components=len(cells),pe_groups=len(macros),
                standard_cells=sum(counts.values()),locked_standard=counts['LOCKED'],placed_standard=counts['PLACED'],
                overlaps=0,off_grid=0,outside_core=0,orientation_errors=0)

def review(folder):
    rows,cells=load(folder)
    data=check(rows,cells)
    key='mac_tag_tie_5'
    m,x,y,r,t,o,s=cells[key]
    pe=next(k for k,c in cells.items() if c[0]=='pe_group_fp4' and c[2]==3072)
    checks={'site':(m,x+1,y,r+1,t,o,s),
            'orientation':(m,x,y,r,t,'R0',s),
            'cell overlap':(m,540,y,540+r-x,t,o,s),
            'PE overlap':('pe_group_fp4',540,3072,389772,746112,'R0','LOCKED')}
    for kind,change in checks.items():
        try:
            target=pe if kind=='PE overlap' else key
            check(rows,{**cells,target:change})
        except AssertionError as exc:
            assert exc.args[0][0]==kind,(kind,exc)
        else:
            raise AssertionError('undetected fault '+kind)
    data['negative_tests']=list(checks)
    data['sha256']={p:digest(folder/p) for p in ('rows.tsv','cells.tsv','ports.txt')}
    return data

if __name__=='__main__':
    print(json.dumps(review(Path(sys.argv[1])),indent=2))
