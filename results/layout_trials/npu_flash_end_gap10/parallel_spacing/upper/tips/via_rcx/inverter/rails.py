"""Use KLayout XOR and GDS labels to verify M1 per pin across a site substitution."""
import klayout.db as db
import json
if not __debug__:raise RuntimeError()
lib=db.Layout()
lib.read('/tmp/leaf.gds')
assert lib.dbu==0.00025 and lib.cells()==4
metal={19,20,30,40,50,60,70,80,90,21,25,35,45,55,65,75,85}
parts={}
for cell in lib.each_cell():
    present={(lib.get_info(i).layer,lib.get_info(i).datatype) for i in lib.layer_indexes()
             if not cell.shapes(i).is_empty() and lib.get_info(i).layer in metal}
    assert present=={(19,0),(19,251)},(cell.name,present)
    polygons=[s.polygon for s in cell.shapes(lib.layer(19,0)).each()]
    labels=[s.text for s in cell.shapes(lib.layer(19,251)).each()]
    key=cell.name.split('_')[0]
    grouped={}
    touched=set()
    assert len(polygons)==len(labels)
    for txt in labels:
        [i]=[j for j,v in enumerate(polygons) if v.inside(db.Point(txt.x,txt.y))]
        assert i not in touched and txt.string not in grouped
        touched.add(i)
        grouped[txt.string]=polygons[i]
    assert set(grouped)==({'VDD','VSS','A','Y'} if key.startswith('INV') else {'VDD','VSS'})
    parts[key]=grouped


def assembly(cells,orient):
    grouped={p:db.Region() for p in ('A','Y','VDD','VSS')}
    for key,x in cells:
        transform=db.Trans(0,orient=='FS',4*x,1080 if orient=='FS' else 0)
        for name,shape in parts[key].items():
            grouped[name].insert(shape.transformed(transform))
    for name,group in grouped.items():
        group.merge()
        assert group.count()==1,(name,str(group))
    return grouped

proof={}
for spacer in ['FILLER','FILLERxp5']:
    for orient in ['N','FS']:
        left=assembly([('INVx1',0),(spacer,162)],orient)
        right=assembly([('INVx2',0)]+([('FILLERxp5',216)] if spacer=='FILLER' else []),orient)
        areas={k:(g^right[k]).area() for k,g in left.items()}
        assert all((g^right[k]).is_empty() for k,g in left.items()),areas
        proof[spacer+'_'+orient]=dict(xor_dbu2=areas,area_dbu2={k:v.area() for k,v in left.items()})
print(json.dumps(dict(dbu_um=lib.dbu,all_shapes_labeled=True,tests=proof),indent=2))
