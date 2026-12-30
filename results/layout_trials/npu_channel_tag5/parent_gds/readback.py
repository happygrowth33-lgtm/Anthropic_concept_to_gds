"""Check all signal polygons vs the previous seam and the full set of terminal shapes."""
from collections import Counter
import csv
import json
from pathlib import Path
import sys
import klayout.db as db
from arrays import sha
from stream import lef_ports,shape_box


def inspect(work,src):
    main=work/'npu_channel_parent.gds'
    assert sha(main)==json.loads((work/'stream.json').read_text())['sha256']
    ly=db.Layout()
    ly.read(str(main))
    t=ly.top_cell()
    assert t.name=='npu_channel_parent_trial' and ly.cells()==7
    boundary=shape_box((0,0,649728,7945392))
    assert ly.dbu==0.00025 and t.bbox()==boundary
    assert [s.bbox() for s in t.shapes(ly.layer(235,0)).each()]==[boundary]
    raw=db.Layout()
    raw.read(str(src/'fix/signal_seam.gds'))
    assert raw.dbu==ly.dbu and raw.top_cell().name=='npu_channel_signal_seam'
    expected={'npu_flash_end_pins':('u_flash',6598848),'npu_strip_pins':('u_strip',0)}
    positions={}
    signal_vias=Counter()
    for inst in t.each_inst():
        name=inst.cell.name
        if name in expected:
            key,dy=expected[name]
            assert inst.property(1)==key and inst.trans==db.Trans(0,4*dy)
            assert name not in positions
            positions[name]=dy
        elif name in ('VIA_VIA56','VIA_VIA67'):
            assert not inst.is_regular_array()
            signal_vias[name]+=1
        else:assert name.startswith('VIA_via8')
    assert set(positions)==set(expected) and signal_vias=={'VIA_VIA56':1092,'VIA_VIA67':3396}
    with (src/'pairs.tsv').open() as f:rows=list(csv.DictReader(f,delimiter='\t'))
    extra={k:db.Region() for k in (40,50,60,70)}
    exterior=Counter()
    metal={str(i):0 for i in (19,20,30,40,50,60,70,80,90)}
    terminals={}
    for name,dy in positions.items():
        child=ly.cell(name)
        assert not list(child.each_inst())
        logical=name.removesuffix('_pins')
        connected={row['to' if 'flash' in name else 'from'] for row in rows}
        assert len(connected)==2230
        want=Counter((p,l,shape_box(b).to_s()) for p,l,b in lef_ports(src/(logical+'.lef')))
        count=0
        for l in ly.layer_indexes():
            info=ly.get_info(l)
            layer=info.layer
            for s in child.shapes(l).each():
                assert layer in (40,50,60,70,80) and info.datatype==0 and s.is_box()
                key=s.property(1)
                assert want.pop((key,layer//10,s.bbox().to_s()),0)==1
                r=s.bbox().moved(0,4*dy)
                count+=1
                if layer==80:
                    metal['80']+=r.area()
                elif key in connected:
                    connected.remove(key)
                else:
                    extra[layer].insert(r)
                    exterior[layer,r.to_s()]+=1
        assert not want and not connected
        terminals[name]=count
    top_pins=0
    labels=0
    for level in [40,50,60,70]:
        pins=Counter()
        conductor=Counter()
        names={}
        for s in t.shapes(ly.layer(level,0)).each():
            if s.is_box():conductor[s.property(1),s.bbox().to_s()]+=1
        for s in t.shapes(ly.layer(level,251)).each():
            key=s.property(1)
            loc=s.bbox().to_s()
            assert s.is_box() and exterior.pop((level,loc),0)==1
            assert key and key not in names
            names[key]=s.bbox()
            pins[key,loc]+=1
            top_pins+=1
        assert pins==conductor
        for s in t.shapes(ly.layer(level,2)).each():
            assert s.is_text()
            v=s.text
            b=names.pop(v.string)
            assert b.contains(db.Point(v.x,v.y))
            labels+=1
        assert not names
    assert top_pins==labels==11828 and sum(exterior.values())==2337
    del exterior
    differences={}
    for layer in [40,50,55,60,65,70]:
        a=db.Region(t.begin_shapes_rec(ly.layer(layer,0)))
        b=db.Region(raw.top_cell().begin_shapes_rec(raw.layer(layer,0)))
        if layer in extra:b+=extra[layer]
        delta=(a^b).area()
        differences[str(layer)]=delta
        if layer in extra:metal[str(layer)]=a.merged().area()
        assert delta==0,(layer,delta)
        print('MATCH',layer,a.count(),b.count(),delta,flush=True)
    metal['90']=db.Region(t.shapes(ly.layer(90,0))).merged().area()
    assert metal['90']==216*6400*7945290*4
    assert metal['80']==1920*4*(649728*3053+649188*623)
    return dict(top=t.name,gds_sha256=sha(main),previous_signal_seam_sha256=sha(src/'fix/signal_seam.gds'),
                dimensions_nm=[649728,7945392],dbu_nm=0.25,child_terminals=terminals,signal_port_boxes=top_pins,
                matched_labels=labels,signal_vias=dict(signal_vias),signal_xor_area_dbu2=differences,
                merged_M1_to_M9_area_dbu2=list(metal.values()))


if __name__=='__main__':
    if not __debug__:raise RuntimeError('enable assertions')
    work,src=map(Path,sys.argv[1:])
    data=inspect(work,src)
    (work/'readback.json').write_text(json.dumps(data,indent=2)+'\n')
    print('CHANNEL_READBACK_OK',data['matched_labels'],data['merged_M1_to_M9_area_dbu2'])
