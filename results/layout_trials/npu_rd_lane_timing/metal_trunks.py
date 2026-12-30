"""Verify the two vertical M7 runs directly in the merged GDS, including both V6 transitions."""
import hashlib
import json
from pathlib import Path
import sys
import klayout.db as db


def shapes(layout,num,box):
    return db.Region(layout.top_cell().begin_shapes_rec_overlapping(layout.layer(num,0),box))


def inspect(gds,target,shifted=False):
    with gds.open('rb') as f:
        digest=hashlib.sha256()
        while raw:=f.read(2**20):
            digest.update(raw)
    ly=db.Layout()
    ly.read(str(gds))
    assert ly.top_cell().name=='npu_rd_lane' and ly.dbu==0.00025
    output=dict(sha256=digest.hexdigest(),dbu_um=ly.dbu,paths={})
    gate_y = 429392 if shifted else 429520
    if shifted:
        # Check the physical spacing at x=1.36 um. Elsewhere there are wires between the track and VSS.
        vss = db.Box(1350*4,429580*4,1370*4,429868*4)
        track = db.Box(1350*4,(gate_y-16)*4,1370*4,(gate_y+16)*4)
        gap = db.Box(1350*4,(gate_y+16)*4,1370*4,429580*4)
        m6 = shapes(ly,60,db.Box(1350*4,gate_y*4,1370*4,429868*4))
        assert (db.Region(vss)-m6).is_empty() and (db.Region(track)-m6).is_empty()
        assert (db.Region(gap)&m6).is_empty()
        output["m6_to_vss_gap_nm_at_x1360"]=gap.height()/4
        assert gap.height()/4==172
    for label,net,x,y1,y2 in [('clock','net13768',1360,331280,gate_y),
                               ('data','u_dp.r1[298]',15248,673872,798928)]:
        core=db.Box((x-16)*4,y1*4,(x+16)*4,y2*4)
        region=db.Box((x-16)*4,(y1-16)*4,(x+16)*4,(y2+16)*4)
        m7=shapes(ly,70,region)
        m6=shapes(ly,60,region)
        v6=shapes(ly,65,region)
        v7=shapes(ly,75,region)
        assert (db.Region(core)-m7).is_empty(), 'M7 corridor gap'
        assert (db.Region(region)&v7).is_empty(), 'unexpected V7'
        cuts=[]
        for poly in v6.each():
            if not poly.bbox().overlaps(region):continue
            b=poly.bbox()
            assert poly.is_box()
            assert (db.Region(poly)-m7).is_empty() and (db.Region(poly)-m6).is_empty()
            cuts.append(dict(x_nm=b.center().x/4,y_nm=b.center().y/4,width_nm=b.width()/4,height_nm=b.height()/4))
        cuts.sort(key=lambda c:c['y_nm'])
        assert [(c['x_nm'],c['y_nm']) for c in cuts]==[(x,y1),(x,y2)],cuts
        output['paths'][label]=dict(net=net,covered_length_nm=y2-y1,covered_width_nm=32,
                                    covered_by_m6_and_m7=cuts,unexpected_intersecting_cuts=0)
        print(label,output['paths'][label],flush=True)
    target.write_text(json.dumps(output,indent=2)+'\n')


if __name__=='__main__':
    assert sys.argv[3:] in ([], ["--shifted"])
    inspect(*map(Path,sys.argv[1:3]), shifted=bool(sys.argv[3:]))
