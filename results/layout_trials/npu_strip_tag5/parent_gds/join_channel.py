"""Replace the pin-only strip reference after matching every landing to the physical strip top."""
from pathlib import Path
from collections import Counter
import json
import sys
import klayout.db as db
from inputs import sha

CHANNEL='40391f10d9b5be3983e9f4114e2ea094bbee299565fde8912488cfc473d26bdd'


def load(path):
    ly=db.Layout()
    ly.read(str(path))
    assert ly.dbu==.00025
    return ly


def records(ly,cell,layer,dt):
    out=Counter()
    for s in cell.shapes(ly.layer(layer,dt)).each():
        assert s.is_box() and s.property(1) is not None
        out[s.property(1).replace('\\',''),s.bbox().to_s()]+=1
    return out


def join(root):
    folder=root/'build'
    original=root/'channel/parent.gds'
    strip=folder/'npu_strip_parent.gds'
    assert sha(original)==CHANNEL
    assert sha(strip)==json.loads((root/'check/parent/audit.json').read_text())['gds_sha256']
    chan=load(original)
    lower=load(strip)
    before=chan.cell('npu_strip_pins')
    assert before is not None and not list(before.each_inst())
    top=chan.top_cell()
    ref,=[r for r in top.each_inst() if r.cell==before]
    assert ref.trans==db.Trans() and ref.property(1)=='u_strip'
    child=lower.top_cell()
    matched={}
    for l in (40,50,60,70,80):
        a=records(chan,before,l,0)
        b=records(lower,child,l,0 if l==80 else 251)
        assert a==b,(l,len(a),len(b),list((a-b).items())[:2],list((b-a).items())[:2])
        matched[str(l)]=sum(a.values())
    assert sum(matched.values())==15085 and matched['80']==3053
    print('MATCHED_PORTS',matched,flush=True)
    before.clear()
    before.name=child.name
    before.copy_tree(child)
    top.name='npu_channel_with_strip_trial'
    dest=folder/'npu_channel_with_strip.gds'
    opts=db.SaveLayoutOptions()
    opts.gds2_write_timestamps=False
    chan.write(str(dest),opts)
    a=load(dest)
    assert a.top_cell().name==top.name and a.top_cell().bbox()==db.Box(0,0,649728*4,7945392*4)
    nested=a.cell(child.name)
    assert a.cell('npu_strip_pins') is None and nested is not None
    assert nested.bbox()==child.bbox()
    # Check that hierarchy transfer copied all scalar, array, transform and layer records.
    def compare_cells(layout,cell):
        return Counter((layout.get_info(i).to_s(),cell.shapes(i).size()) for i in layout.layer_indexes() if cell.shapes(i).size())
    def compare_refs(cell):
        return Counter((r.cell.name.split('$')[0],str(r.trans),r.na,r.nb,str(r.a),str(r.b),r.property(1))
                       for r in cell.each_inst())
    assert compare_refs(child)==compare_refs(nested)
    assert compare_cells(lower,child)==compare_cells(a,nested)
    for l in [40,50,60,70,80]:
        assert records(lower,child,l,251)==records(a,nested,l,251)
        assert records(lower,child,l,0)==records(a,nested,l,0)
    report=dict(scope='Parent channel and routed strip. Flash and 15 strip child interiors excluded.',
                inputs=dict(strip=sha(strip),channel=CHANNEL),sha256=sha(dest),top=top.name,
                interface_shapes_by_layer=matched,signal_pins=12032,power_rails=3053,
                reference_records=sum(compare_refs(child).values()),differences=0)
    (folder/'joined.json').write_text(json.dumps(report,indent=2)+'\n')
    print('JOIN_OK',dest.stat().st_size,report['sha256'])


if __name__=='__main__':
    if not __debug__:raise RuntimeError('requires assertions')
    join(Path(sys.argv[1]))
