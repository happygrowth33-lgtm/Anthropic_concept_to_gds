"""Independent KLayout check of actual cut positions in the three seams of the merged GDS."""
import json,hashlib,re
from pathlib import Path
import sys
import klayout.db as db


def inspect(gds,folder,rev):
    l=db.Layout()
    l.read(str(gds))
    assert l.dbu==0.00025
    top=l.top_cell()
    assert top.name=='attn_tile'
    plan=[list(map(int,line.split()[1:])) for line in (folder/'plan.txt').read_text().splitlines()]
    # The bands also intersect the spines. Verify those other cuts
    # independently by comparing their exact residual geometry between runs.
    originals={}
    if rev=='original':
        for line in (folder/'base.def').open():
            if '+ ROUTED M5' in line and 'VIA56' in line:
                x,y,jog,u=map(int,re.search(r'M5 \( (\d+) (\d+) \) \( \* (\d+) \) VIA56 \( (\d+) \* \)',line).groups())
                assert (x,y,u) not in originals
                originals[x,y,u]=jog
        assert len(originals)==1264
    groups={}
    for b in (70848,627264,1183680):
        ROI=db.Box(0,4*b,4*1880928,4*(b+1728))
        paths=[row for row in plan if row[1]==b-42]
        data={'shifted_paths':len(paths)}
        for layer,idx,width,height,minimum in [('V5',55,24,32,33),('V6',65,32,32,45)]:
            li=l.layer(idx,0)
            reg=db.Region(top.begin_shapes_rec_overlapping(li,ROI))&db.Region(ROI)
            reg.merge()
            # Compare the entire KLayout region to the intended rectangles,
            # including their cut widths and both enclosures' center coordinates.
            known=db.Region()
            for ax,ay,bx,by,lo,p,hi in paths:
                if rev=='original':
                    track=originals[ax,ay,bx]
                    cuts=[(ax,track),(bx,track)] if layer=='V5' else []
                else:
                    cuts=[(ax,lo),(bx,hi)] if layer=='V5' else [(p,lo),(p,hi)]
                for x,y in cuts:
                    known.insert(db.Box(4*x-2*width,4*y-2*height,4*x+2*width,4*y+2*height))
            remain=(reg-known).merged()
            assert (known-reg).is_empty() and (known^reg^remain).is_empty()
            assert reg.size()==known.size()+remain.size(),(b,layer,known.size(),reg.size())
            ext=sorted(str(polygon) for polygon in remain.each())
            data[layer]={'cuts':reg.size(),'route_cuts':known.size(),'spacing_nm':minimum,
                         'spacing_markers':reg.space_check(minimum*4).size(),
                         'other_cuts':len(ext),'other_cuts_sha256':hashlib.sha256(repr(ext).encode()).hexdigest()}
        groups[b]=data
    result=dict(scope='KLayout applied to every V5 and V6 cut in the three 1.728 um seams',revision=rev,bands=groups)
    for layer in ('V5','V6'):
        result[layer]={k:sum(x[layer][k] for x in groups.values()) for k in ('cuts','spacing_markers')}
    other=folder/(('repaired' if rev=='original' else 'original')+'_cuts.json')
    if other.is_file():
        before=json.loads(other.read_text())
        for b,entry in groups.items():
            for layer in ('V5','V6'):
                assert entry[layer]['other_cuts_sha256']==before['bands'][str(b)][layer]['other_cuts_sha256']
        print('UNCHANGED_RESIDUAL_CUT_GEOMETRY',flush=True)
    (folder/(rev+'_cuts.json')).write_text(json.dumps(result,indent=2)+'\n')
    print(rev,result['V5'],result['V6'],flush=True)


if __name__=='__main__':
    inspect(Path(sys.argv[1]),Path(sys.argv[2]),sys.argv[3])
