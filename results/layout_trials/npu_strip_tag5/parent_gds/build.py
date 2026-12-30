"""Write the parent strip with exact signal widths, power arrays and transformed LEF terminals."""
from pathlib import Path
from collections import Counter
import json
import sys
import klayout.db as db
from inputs import dimensions,lef,sha,nets
from shapes import layers,wire,instances,ports,masters,supply

TOP='npu_strip_parent_trial'
EXTENT=(0,0,649728,6596160)


def rect(b):return db.Box(*[int(v*4) for v in b])


def write(root,tech,baseline):
    out=root/'build'
    info=json.loads((out/'inputs.json').read_text())
    source=root/'old/routing/npu_strip_tag5_trial.def' if baseline else out/'npu_strip.def'
    digest=sha(source)
    assert digest==info['before' if baseline else 'after']
    ly=db.Layout()
    ly.dbu=.00025
    top=ly.create_cell(TOP)
    top.shapes(ly.layer(235,0)).insert(rect(EXTENT))
    xforms=[]
    boxes={}
    stats=Counter()
    for n,k,x,y,orient in instances(source):
        path=root/'refs'/(k+'.lef')
        if k not in boxes:
            assert sha(path)==info['interfaces'][k]['selected']
            box=ly.create_cell(k+'_pins')
            boxes[k]=box
            for name,direction,kind,layer,b in lef(path):
                item=box.shapes(ly.layer(layers(layer),0)).insert(rect(b))
                item.set_property(1,name)
        w,h=info['interfaces'][k]['size_nm']
        flipped=orient=='FS'
        tr=db.Trans(0,flipped,x*4,4*(y+h if flipped else y))
        ref=top.insert(db.CellInstArray(boxes[k].cell_index(),tr))
        ref.set_property(1,n)
        xforms.append([n,k,x,y,orient])
    assert len(xforms)==15 and len(boxes)==7
    terminals=Counter()
    for name,l,b in ports(source):
        layer=layers(l)
        pin=top.shapes(ly.layer(layer,251)).insert(rect(b))
        pin.set_property(1,name)
        if l!='M8':
            assert name not in ['VDD','VSS']
            top.shapes(ly.layer(layer,0)).insert(rect(b)).set_property(1,name)
            terminals[l]+=1
        if l!='M8' or b[2]-b[0]>40:
            top.shapes(ly.layer(layer,2)).insert(db.Text(name,db.Trans(rect(b).center())))
            stats['signal_labels' if l!='M8' else 'supply_labels']+=1
    assert sum(terminals.values())==stats['signal_labels']==12032 and stats['supply_labels']==3053
    via={}
    for name,parts in masters(source,tech).items():
        c=ly.create_cell('VIA_'+name)
        via[name]=c.cell_index()
        for layer,b in parts:c.shapes(ly.layer(layers(layer),0)).insert(rect(b))
    rails,rows=supply(source)
    for y,label in rails.items():
        top.shapes(ly.layer(80,0)).insert(rect((0,y-240,649728,y+240))).set_property(1,label)
    for label,v,x,y,count in rows:
        t=db.Trans(x*4,y*4)
        if count==1:array=db.CellInstArray(via[v],t)
        else:array=db.CellInstArray(via[v],t,db.Vector(0,4320*4),db.Vector(0,0),count,1)
        top.insert(array).set_property(1,label)
        stats['sites_'+label]+=count
    print('STRIP_CHILDREN',len(xforms),'PORTS',sum(terminals.values()),'RAILS',len(rails),len(rows),flush=True)
    counts=Counter()
    for name,body in nets(source):
        drawn=False
        for l,b in wire(body):
            counts[l]+=1
            if l in via:
                item=top.insert(db.CellInstArray(via[l],db.Trans(b[0]*4,b[1]*4)))
            else:
                item=top.shapes(ly.layer(layers(l),0)).insert(rect(b))
            item.set_property(1,name)
            drawn=True
        stats['net_records']+=1
        stats['routed']+=int(drawn)
    assert stats['routed']==73989 and stats['net_records']==78988
    assert counts['VIA45']==(922 if baseline else 924) and counts['sg_bar']==(0 if baseline else 4)
    assert top.bbox()==rect(EXTENT)
    if baseline:ly.delete_cell(via['sg_bar'])
    assert ly.top_cell().name==TOP
    stem='original' if baseline else 'npu_strip_parent'
    target=out/(stem+'.gds')
    opt=db.SaveLayoutOptions()
    opt.gds2_write_timestamps=False
    ly.write(str(target),opt)
    result=dict(top=TOP,scope='Strip routing, M7-M8 grid and child pin-only LEF views',baseline=baseline,
                sha256=sha(target),def_sha256=digest,tech_sha256=sha(tech),dbu_nm=ly.dbu*1000,
                extents_nm=EXTENT,signal_segments=counts,ports=terminals,placement=xforms,
                stats=stats,via_references=len(rows),klayout=db.__version__)
    (out/(stem+'.json')).write_text(json.dumps(result,indent=2)+'\n')
    print('STRIP_GDS',target.name,result['sha256'],target.stat().st_size,counts)


if __name__=='__main__':
    if not __debug__:raise ValueError('requires assertions')
    write(Path(sys.argv[1]),Path(sys.argv[2]),sys.argv[3]=='original')
