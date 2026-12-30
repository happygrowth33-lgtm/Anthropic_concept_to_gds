"""Stream the complete parent routing with only the two child pin abstracts."""
from collections import Counter
from decimal import Decimal
from pathlib import Path
import json
import sys
import klayout.db as db
from arrays import sha, INPUT


def nm(txt):
    u=Decimal(txt)*1000
    assert int(u)==u
    return int(u)


def lef_ports(path):
    name=layer=None
    with path.open() as f:
        for ln in f:
            row=ln.split()
            if not row:continue
            if row[0]=='OBS':break
            if row[0]=='PIN':name=row[1]
            elif row[0]=='LAYER':layer=row[1]
            elif row[0]=='RECT':
                assert name and layer in ('M4','M5','M6','M7','M8') and len(row)==6
                yield name,int(layer[1]),tuple(nm(x) for x in row[1:5])
            elif row[0] in ('POLYGON','PATH','VIA'):raise ValueError(row)


def shape_box(rect):
    return db.Box(*(4*v for v in rect))


def insert_child(ly,c,folder):
    name=c.name
    assert c.is_empty()
    rows=Counter()
    pins=Counter()
    for ln in (folder/'fix'/(name+'.txt')).read_text().splitlines():
        row=ln.split()
        if row[0]=='PORT':pins[row[1],int(row[3][1]),tuple(map(int,row[4:]))]+=1
    for ln in (folder/(name+'.rails')).read_text().splitlines():
        label,*xy=ln.split()
        pins[label,8,tuple(map(int,xy))]+=1
    count=0
    for label,level,rect in lef_ports(folder/(name+'.lef')):
        assert pins.pop((label,level,rect),0)==1,(label,level,rect)
        is_power=label in ['VDD','VSS']
        assert is_power==(level==8)
        shape=c.shapes(ly.layer(10*level,0)).insert(shape_box(rect))
        shape.set_property(1,label)
        rows['M'+str(level)]+=1
        count+=1
    assert not pins
    assert count=={'npu_strip':15085,'npu_flash_end':7216}[name]
    c.name=name+'_pins'
    return dict(rows)


def build(platform,folder,work):
    counts=json.loads((work/'arrays.json').read_text())
    assert counts['def_sha256']==INPUT and sha(work/'templates.def')==counts['reduced_sha256']
    tech=db.Technology()
    tech.load(str(platform/'KLayout/asap7.lyt'))
    options=tech.load_layout_options
    params=options.lefdef_config
    params.lef_files=[str(platform/'lef/asap7_tech_1x_201209.lef'),str(folder/'npu_strip.lef'),str(folder/'npu_flash_end.lef')]
    options.lefdef_config=params
    ly=db.Layout()
    ly.read(str(work/'templates.def'),options)
    top=ly.top_cell()
    assert top.name=='npu_channel' and ly.cells()==7 and ly.dbu==0.00025
    assert top.bbox()==shape_box((0,0,649728,7945392))
    children={};singles=[];original=[]
    for item in top.each_inst():
        n=item.cell.name
        if n.startswith('VIA_via8'):
            singles.append(item)
            original.append((n,item.trans.disp.x,item.trans.disp.y))
        if n.startswith('npu_'):
            assert n in ('npu_strip','npu_flash_end') and n not in children
            children[n]=item.trans.disp.y
            assert item.trans==db.Trans(0,children[n])
    assert children=={'npu_strip':0,'npu_flash_end':4*6598848}
    assert sorted(original)==sorted((m['master'],4*m['x'],4*m['y']) for m in counts['samples'])
    for item in singles:item.delete()
    for ref in counts['references']:
        master=ly.cell(ref['master'])
        assert master is not None
        start=db.Trans(4*ref['x'],4*ref['y'])
        a,b=db.Vector(4*ref['dx'],0),db.Vector(0,4*ref['dy'])
        item=top.insert(db.CellInstArray(master.cell_index(),start,a,b,ref['nx'],ref['ny']))
        item.set_property(1,ref['supply'])
    terminal={name:insert_child(ly,ly.cell(name),folder) for name in children}
    # Keep every pin datatype and text label. Conductive copies of signal
    # ports match the project's post-merge pin drawing step. All supply
    # pin polygons are already covered by the original 216 full M9 stripes.
    ports={}
    for level in [4,5,6,7]:
        source=top.shapes(ly.layer(level*10,251))
        dest=top.shapes(ly.layer(level*10,0))
        ports['M'+str(level)]=source.size()
        for pin in source.each():
            assert pin.is_box() or pin.is_polygon()
            assert pin.area()==pin.bbox().area()
            label=pin.property(1)
            assert label
            shape=dest.insert(pin.bbox())
            shape.set_property(1,label)
    assert sum(ports.values())==11828
    m9pins=db.Region(top.shapes(ly.layer(90,251)))
    m9=db.Region(top.shapes(ly.layer(90,0)))
    assert (m9pins^m9).is_empty() and m9.merged().count()==216
    top.name='npu_channel_parent_trial'
    opts=db.SaveLayoutOptions()
    opts.gds2_write_timestamps=False
    output=work/'npu_channel_parent.gds'
    ly.write(str(output),opts)
    info=dict(scope='All channel-level signal and power routing with child LEF pins only',top=top.name,
              database_unit_nm=ly.dbu*1000,signal_ports=ports,child_boxes=terminal,
              sha256=sha(output),klayout=db.__version__,def_sha256=INPUT,arefs=len(counts['references']),
              sizes_nm=[649728,7945392],signal_vias={'V5':1092,'V6':3396})
    (work/'stream.json').write_text(json.dumps(info,indent=2)+'\n')
    print('CHANNEL_STREAM',info)


if __name__=='__main__':
    if not __debug__:raise RuntimeError('assertions required')
    build(*(Path(x) for x in sys.argv[1:]))
