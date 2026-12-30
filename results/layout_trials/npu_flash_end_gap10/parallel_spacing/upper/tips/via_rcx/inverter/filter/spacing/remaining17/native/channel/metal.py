"""Read the actual upper layers of the placed R3 flash without expanding standard cells."""
from pathlib import Path
import hashlib,json,sys
from collections import Counter
import klayout.db as db
if not __debug__:raise RuntimeError('Checks required')
def rect(s):
    b=s.bbox()
    assert s.area()==b.area() and b.width()>0 and b.height()>0
    return [b.left,b.bottom,b.right,b.top]
def main(src,out):
    with src.open('rb') as f:digest=hashlib.file_digest(f,'sha256').hexdigest()
    assert digest=='70824626ff2c6a11a7608be704c136989af72d133a0559310fec29f3dfec2bc4'
    ly=db.Layout();lm=db.LayerMap()
    for j,n in enumerate([75,80,85,90]):lm.map(db.LayerInfo(n,0),j)
    o=db.LoadLayoutOptions();o.set_layer_map(lm,False);ly.read(str(src),o)
    t=ly.top_cell()
    assert t.name=='npu_flash_end' and ly.dbu==0.00025
    assert t.bbox(ly.layer(85,0)).empty() and t.bbox(ly.layer(90,0)).empty()
    # Independently retain both port and routed shapes, even if their rectangles coincide.
    m8=[[s.property(1),rect(s)] for s in t.shapes(ly.layer(80,0)).each()]
    print('READ',len(m8),Counter(s[0] for s in m8),flush=True)
    via=ly.cell('VIA_v7_bars_288_406')
    assert via is not None
    cuts=[rect(s) for s in via.shapes(ly.layer(75,0)).each()]
    metal=[rect(s) for s in via.shapes(ly.layer(80,0)).each()]
    moves=[]
    for inst in t.each_inst():
        if inst.cell_index!=via.cell_index():continue
        tr=inst.trans
        assert not inst.is_complex() and tr==db.Trans(tr.disp) and inst.na*inst.nb<=1
        moves.append([inst.property(1),tr.disp.x,tr.disp.y])
    print('V7',len(moves),moves[:2],len(cuts),metal[:1],flush=True)
    result=dict(gds_sha256=digest,dbu_nm=0.25,top=t.name,M8=m8,north_v7=moves,via_cuts=cuts,via_top=metal,unused_layers=['V8','M9'])
    (out/'geometry.json').write_text(json.dumps(result,separators=(',',':'))+'\n')
if __name__=='__main__':main(*map(Path,sys.argv[1:3]))
