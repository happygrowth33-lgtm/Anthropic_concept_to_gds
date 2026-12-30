"""Reopen both hierarchies in KLayout, compare all physical pins and write identical probe points."""
from collections import Counter
from pathlib import Path
import json, sys
import klayout.db as db
from inputs import sha, lef, dimensions
if not __debug__:raise RuntimeError('checks required')
CHILD='npu_hbm_end'
def bbox(box):return (box.left,box.bottom,box.right,box.top)
def pins(layout,cell,datatype):
    for layer in (40,50,60,70):
        for s in cell.shapes(layout.layer(layer,datatype)).each():
            assert s.is_box() and s.property(1)
            yield s.property(1),layer,bbox(s.box)
def pin_records(folder):
    deffile=folder/'6_final.def'
    netlist=folder/'6_final.v'
    assert sha(deffile)=='ebacb1dbfac40aefeab0d2829c7e3ba4b57418807d6f3bf241dd183efc658443'
    assert sha(netlist)=='cc4ccf01d2077691b4eaafbbe16d7a5b0ba144cf740bb17a7e5e1ff6eeb72921'
    fragments=[];mapping={};terminals={}
    with deffile.open() as f:
        for line in f:
            if line.startswith('PINS '):break
        assert line.split()[1]=='10058'
        for line in f:
            if line.startswith('END PINS'):break
            t=line.split()
            if t[0]=='-':
                assert t[2:4]==['+','NET'] and not fragments and t[1] not in mapping
                port=t[1];wire=t[4];mapping[port]=wire
            elif t[1]=='LAYER':fragments.append((int(t[2][1])*10,*map(int,(t[4],t[5],t[8],t[9]))))
            elif t[1]=='FIXED':
                assert t[6]=='N' and fragments
                dx,dy=int(t[3]),int(t[4])
                for layer,x,y,u,v in fragments:
                    key=(wire,layer,((x+dx)*4,(y+dy)*4,(u+dx)*4,(v+dy)*4))
                    assert key not in terminals
                    terminals[key]=port
                fragments.clear()
            else:assert t[1]=='PORT'
    assigns={}
    with netlist.open() as f:
        for line in f:
            if line.strip().startswith('assign '):
                _,left,equals,right=line.strip().rstrip(';').split()
                assert equals=='=' and left not in assigns
                assigns[left]=right
    assert not fragments and len(mapping)==10058 and len(terminals)==10146
    assert len(assigns)==28 and assigns=={k:v for k,v in mapping.items() if k!=v}
    assert len(set(mapping.values()))==10037
    return terminals,assigns

def collect(source,updated,d,ref):
    ly=db.Layout()
    ly.read(str(source))
    top=ly.top_cell()
    assert ly.dbu==.00025 and top.name==('npu_strip_hbm_trial' if updated else 'npu_strip_parent_trial')
    assert bbox(top.bbox())==(0,0,649728*4,6596160*4)
    expected=Counter((name,int(m[1])*10,tuple(k*4 for k in b)) for name,_,_,m,b in lef(ref))
    assert len(expected)==sum(expected.values())==10146
    terms,assigns=pin_records(ref.parent)
    rows=[];placements=[];contacts=Counter();covered=Counter()
    for i in top.each_inst():
        name=i.cell.name
        if name.startswith('VIA_'):continue
        owner=i.property(1)
        assert owner and not i.is_regular_array()
        active=owner=='u_end'
        if active:
            assert name==(CHILD if updated else CHILD+'_pins')
            assert i.trans==db.Trans(0,False,20736,0)
            assert bbox(i.bbox())==(20736,0,995328,259200)
        else:assert name.endswith('_pins')
        placements.append([owner,name.removesuffix('_pins'),str(i.trans)])
        physical=Counter(pins(ly,i.cell,251 if active and updated else 0))
        if active:
            if updated:
                assert physical==Counter(terms.keys())
                physical=Counter((terms[k],k[1],k[2]) for k in physical.elements())
            assert physical==expected,(list((physical-expected).items())[:2],list((expected-physical).items())[:2])
            for (pin,layer,box),n in physical.items():
                contacts[pin if pin in ('VDD','VSS') else 'M'+str(layer//10)]+=n
            if updated:
                for l in (40,50,60,70):
                    for s in i.cell.shapes(ly.layer(l,0)).each():
                        key=s.property(1),l,bbox(s.bbox())
                        if key in terms and (s.is_box() or (s.is_path() and s.path.num_points()==2 and s.path.polygon().is_box())):
                            covered[terms[key],l,key[2]]+=1
        for pin,layer,b in physical.elements():
            tr=i.trans*db.Box(*b).center()
            rows.append((owner,pin,layer,tr.x,tr.y))
    assert len(placements)==15 and len({r[0] for r in placements})==15
    for layer in (40,50,60,70,80):
        for s in top.shapes(ly.layer(layer,2)).each():
            assert s.is_text()
            t=s.text
            rows.append(('PIN',t.string,layer,t.trans.disp.x,t.trans.disp.y))
    assert len(rows)==162077,(len(rows),contacts)
    assert sum(r[0]=='PIN' for r in rows)==15085
    assert sum(r[1] in ('VDD','VSS') for r in rows)==4947
    if updated:
        missing=expected-covered
        print('NOT_EXACT_DRAWING',len(missing),list(missing.items())[:3],flush=True)
        assert not missing
    rows.sort();placements.sort()
    result=d/('after.tsv' if updated else 'before.tsv')
    with result.open('x') as f:
        for row in rows:print(*row,sep='\t',file=f)
    print(top.name,contacts,len(rows),sha(result),flush=True)
    return dict(probes=sha(result),aliases=assigns,ports=contacts,placements=placements)
def run(before,after,ref,measured,d):
    o=json.loads((measured/'inputs.json').read_text())['interfaces'][CHILD]
    g=json.loads((measured/'npu_strip_parent_extracted.json').read_text())
    a=json.loads((measured.parent/'hbm/measured/strip.json').read_text())
    assert sha(before)==g['gds_sha256']==a['source'] and sha(after)==a['sha256']
    assert sha(ref)==o['selected'] and dimensions(ref)==(243648,64800)
    left=collect(before,False,d,ref)
    right=collect(after,True,d,ref)
    assert left==right and (d/'before.tsv').read_bytes()==(d/'after.tsv').read_bytes()
    assert right['ports']['VDD']==right['ports']['VSS']==45 and right['ports'].total()==10146
    right.update(source=a['source'],strip=a['sha256'],lef=sha(ref),matched_signal_pins=10056,
                 matched_supply_rectangles=90,actual_metal_covered=10146,probe_count=162077,
                 signal_probes=157130,power_probes=4947,dbu_nm=.25,approved=False)
    (d/'pins.json').write_text(json.dumps(right,indent=2)+'\n')
    print('PINS_MATCH',sha(d/'pins.json'),flush=True)
if __name__=='__main__':run(*map(Path,sys.argv[1:]))
