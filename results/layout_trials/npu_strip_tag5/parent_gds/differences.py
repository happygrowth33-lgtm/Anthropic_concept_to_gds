"""Check GDS hierarchy on readback and describe all geometry differences at the two clocks."""
from collections import Counter
from pathlib import Path
import json
import sys
from inputs import sha
from join_channel import load,CHANNEL,records


def content(ly,cell,layer):
    current=Counter()
    for obj in cell.shapes(layer).each():
        if obj.is_box():kind,shape='box',obj.box
        elif obj.is_text():kind,shape='text',obj.text
        elif obj.is_path():kind,shape='path',obj.path
        elif obj.is_polygon():kind,shape='polygon',obj.polygon
        else:raise ValueError(obj)
        current[(kind,shape.to_s(),obj.property(1))]+=1
    return current


def refs(cell):
    def norm(n):
        n=n.split('$')[0]
        return 'strip' if n in ('npu_strip_pins','npu_strip_parent_trial') else n
    return Counter((norm(r.cell.name),r.trans.to_s(),r.na,r.nb,r.a.to_s(),r.b.to_s(),r.property(1))
                   for r in cell.each_inst())


def same(a,one,b,two):
    kinds=lambda ly,c:{ly.get_info(i).to_s():i for i in ly.layer_indexes() if c.shapes(i).size()}
    x,y=kinds(a,one),kinds(b,two)
    assert set(x)==set(y),(one.name,two.name,x,y)
    for k,i in x.items():
        first=content(a,one,i)
        second=content(b,two,y[k])
        assert first==second,(one.name,k,list((first-second).keys())[:2])
    assert refs(one)==refs(two),(one.name,list((refs(one)-refs(two)).keys())[:3])


def compare(before,after):
    before_top=before.top_cell()
    after_top=after.top_cell()
    for c in before.each_cell():
        if c!=before_top:same(before,c,after,after.cell(c.name))
    assert after.cells()==before.cells()+1
    allowed={'ck_t[0]','ck_t[1]'}
    new=[]
    for i in before.layer_indexes():
        j=after.find_layer(before.get_info(i))
        a,b=content(before,before_top,i),content(after,after_top,j)
        assert not a-b
        for part in (b-a).elements():
            kind,shape,net=part
            assert kind=='box' and net in allowed,(i,part)
            new.append([net,before.get_info(i).layer,shape])
    a,b=refs(before_top),refs(after_top)
    assert not a-b
    added=[]
    for master,tr,na,nb,dx,dy,net in (b-a).elements():
        assert net in allowed and master in ('VIA_sg_bar','VIA_VIA45')
        added.append([net,master,tr])
    assert Counter((net,layer) for net,layer,_ in new)=={(net,l):1 for net in allowed for l in [40,50]}
    assert Counter((net,via) for net,via,_ in added)=={(net,'VIA_'+v):n for net in allowed for v,n in [('sg_bar',2),('VIA45',1)]}
    return dict(added_metal_dbu=sorted(new),added_references_dbu=sorted(added),
                removed=0,other_nets_changed=0,dbu_nm=before.dbu*1000)


def inspect(root):
    build=root/'build'
    fixed=load(build/'npu_strip_parent.gds')
    before=load(build/'original.gds')
    result=compare(before,fixed)
    del before
    upper=load(root/'channel/parent.gds')
    merged=load(build/'npu_channel_with_strip.gds')
    joined=json.loads((build/'joined.json').read_text())
    assert sha(root/'channel/parent.gds')==CHANNEL
    assert sha(build/'npu_channel_with_strip.gds')==joined['sha256']
    assert sha(build/'npu_strip_parent.gds')==joined['inputs']['strip']
    # Every strip layer, instance, power-via master and array span must survive the copy.
    valid=set()
    for c in fixed.each_cell():
        same(fixed,c,merged,merged.cell(c.name))
        valid.add(c.name)
    # Verify all parent shapes and all other cells, including V8 templates,
    # arrays, straps and the upper flash terminals, against the checked GDS.
    for c in upper.each_cell():
        if c.name=='npu_strip_pins':continue
        other=merged.top_cell() if c==upper.top_cell() else merged.cell(c.name)
        same(upper,c,merged,other)
        valid.add(other.name)
    for c in merged.each_cell():
        if c.name in valid:continue
        base=c.name.split('$')[0]
        assert base in valid and base.startswith('VIA_')
        same(merged,c,merged,merged.cell(base))
    rails=records(upper,upper.cell('npu_strip_pins'),80,0)
    assert rails==records(merged,merged.cell('npu_strip_parent_trial'),80,0)
    power=json.loads((root/'channel/parent_power.json').read_text())
    assert power['gds_sha256']==CHANNEL and power['components']=={'VDD':1,'VSS':1}
    assert sum(power['sites'].values())==397008
    check=json.loads((root/'check/combined_extracted.json').read_text())
    assert check['gds_sha256']==joined['sha256'] and check['opens']==check['shorts']==check['isolated_islands']==0
    result.update(strip_sha256=joined['inputs']['strip'],channel_sha256=joined['sha256'],
                  original_strip_sha256=sha(build/'original.gds'),upper_sha256=CHANNEL,
                  upper_changes=0,strip_copy_changes=0,M8_equivalent_rails=sum(rails.values()),
                  V8_arrays=sum(power['sites'].values()),V8_cuts=sum(power['cuts'].values()),
                  M9_straps=power['straps_M9'],combined_supply_components=power['components'],
                  power_proof='M4-M8 extraction and full comparison of upper references, masters, M8 terminals and M9 metal.')
    print('VERIFIED_HIERARCHY',merged.cells(),result['M8_equivalent_rails'],len(result['added_references_dbu']))
    (root/'check/changed.json').write_text(json.dumps(result,indent=2)+'\n')


if __name__=='__main__':
    if not __debug__:raise RuntimeError('requires assertions')
    inspect(Path(sys.argv[1]))
