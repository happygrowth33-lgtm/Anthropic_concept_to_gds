"""Check the three launch-side VIA12 contacts against the actual extracted GDS."""
from pathlib import Path
import klayout.db as db
import json
if not __debug__:raise RuntimeError('Enable assertions')
where=Path('/work')
cases=json.loads((where/'cases.json').read_text())['cases']
def get(layout):
    lay=db.Layout()
    lay.read(str(layout))
    assert lay.dbu==0.00025
    return lay
def tagged(lay,k):
    cell=lay.cell(k+'_ASAP7_75t_R')
    labels=[t.text for t in cell.shapes(lay.layer(19,251)).each()]
    parts=[k.polygon for k in cell.shapes(lay.layer(19,0)).each()]
    out={}
    for t in labels:
        [p]=[k for k in parts if k.inside(db.Point(t.x,t.y))]
        assert t.string not in out
        out[t.string]=db.Region(p)
    return out
def move(x,y):
    return db.Trans(4*x,4*y)
def shape(lay,layer,cut):
    return db.Region(lay.cell('npu_flash_end').begin_shapes_rec_touching(lay.layer(layer,0),cut)).merged()
def gate(lay,v,r):
    parts=tagged(lay,'DFFHQNx'+str(v))
    assert set(parts)=={'CLK','D','QN','VDD','VSS'}
    for key,region in list(parts.items()):
        parts[key]=region.transformed(move(r['x'],r['y']))
    kind=r['filler'] if v==1 else 'FILLERxp5' if r['filler']=='FILLER' else None
    if kind:
        for k,f in tagged(lay,kind).items():
            parts[k]+=f.transformed(move(r['x']+(1080 if v==1 else 1134),r['y']))
    return parts
left,right=(get(where/(v+'.gds')) for v in ['base','trial'])
summary=[]
for r in cases:
    x,y=r['via']
    via=db.Box((x-9)*4,(y-9)*4,(x+9)*4,(y+9)*4)
    box=db.Region(via)
    a,b=gate(left,1,r),gate(right,2,r)
    for key in ['D','CLK','VSS','VDD']:
        assert (a[key]^b[key]).is_empty(),(r['register'],key)
    overlap=[]
    for lay,parts in [(left,a),(right,b)]:
        qn=parts['QN']
        v1=shape(lay,21,via)
        assert (v1&box).area()==box.area()
        m1=shape(lay,19,via)
        m2=shape(lay,20,via)
        assert (box-m1).is_empty() and (box-m2).is_empty()
        overlap.append((qn&box).area()/16)
        assert overlap[-1]>0
    summary.append(dict(source=r['source'],via_nm=[x,y],cut_nm2=box.area()/16,
                  pin_overlap_nm2=overlap,actual_enclosure_both_layers=True,
                  same_supply_and_data_clock=True,qn_xor_nm2=(a['QN']^b['QN']).area()/16))
print('CONTACTS',[(k['source'],k['pin_overlap_nm2']) for k in summary])
(where/'contacts.json').write_text(json.dumps(summary,indent=2)+'\n')
