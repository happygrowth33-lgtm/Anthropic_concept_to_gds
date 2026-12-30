"""Audit both unmodified channel trials against all R3 LEF ports and all parent V8 placements."""
from collections import Counter,defaultdict
from pathlib import Path
import csv,hashlib,json,sys
import klayout.db as db
from power import template,box
from stream import lef_ports
if not __debug__:raise RuntimeError('Use assertions')
offset=4*6598848
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def inspect(path,expected,pins):
    assert sha(path)==expected
    ly=db.Layout();ly.read(str(path))
    t=ly.top_cell()
    assert ly.dbu==0.00025
    flash,=[i for i in t.each_inst() if i.cell.name=='npu_flash_end_pins']
    assert flash.trans==db.Trans(0,offset) and not flash.is_complex() and flash.property(1)=='u_flash'
    assert not list(flash.cell.each_inst())
    got=Counter((s.property(1),n,box(s)) for n in [4,5,6,7,8] for s in flash.cell.shapes(ly.layer(10*n,0)).each())
    assert got==pins and len(pins)==7216 and max(got.values())==1
    rails={}
    for label,n,rect in got:
        if n!=8:continue
        a,b,c,d=rect
        mid=(b+d)//2
        assert mid not in rails and d-b==1920 and label in ['VDD','VSS']
        rails[mid]=(label,rect)
    assert len(rails)==623 and max(rails)==1344870*4
    assert t.shapes(ly.layer(85,0)).size()==0
    stripes={}
    for s in t.shapes(ly.layer(90,0)).each():
        x,y,u,v=box(s);mid=(x+u)//2
        assert mid not in stripes and u-x==6400 and y==0 and v==7945290*4
        stripes[mid]=s.property(1)
    assert Counter(stripes.values())=={'VDD':108,'VSS':108}
    refs=[i for i in t.each_inst() if i.cell.name.startswith('VIA_via8')]
    assert len(refs)==5
    sites=defaultdict(set);cuts=Counter();touched=Counter();widths=Counter()
    for a in refs:
        w,m=template(a.cell,ly);net=a.property(1)
        tr=a.trans
        assert tr==db.Trans(tr.disp) and not a.is_complex()
        for j in range(a.nb):
            xx=tr.disp.x+j*a.b.x; yy=tr.disp.y+j*a.b.y-offset
            for i in range(a.na):
                x,y=xx+i*a.a.x,yy+i*a.a.y
                if y+960<0:continue
                via_center=4000+12000*((x-4000+6000)//12000)
                label,(l,b,r,topy)=rails[y]
                assert net==label==stripes[via_center]
                assert l<=x-w<x+w<=r and b==y-960<y+960==topy
                assert via_center-3200<=x-w<x+w<=via_center+3200
                assert 0<=y+offset-936<y+offset+936<=7945290*4
                assert via_center not in sites[y]
                sites[y].add(via_center);cuts[net]+=m;touched[net]+=1;widths[str(w/2)]+=1
    assert set(sites)==set(rails)
    for y in rails:assert sites[y]=={x for x in stripes if stripes[x]==rails[y][0]}
    assert touched=={'VDD':311*108,'VSS':312*108} and cuts.total()==touched.total()*85-5*312
    report=dict(top=t.name,sha256=expected,location_nm=[0,offset//4],signal_pin_shapes=len(pins)-len(rails),
        rails=len(rails),V8_sites=touched,V8_cuts_from_templates=cuts,via_base_width_nm=widths,
        per_rail=108,M9_straps=len(stripes),extra_V8=0,missing_V8=0,overhang=0)
    print('VALID',report,flush=True)
    return report,rails
def main(parent,strip,lef,folder):
    assert sha(lef)=='e996beabde1b7ca4765d98109d3ee05f39560269ee12f900008f300851c1f4d3'
    pins=Counter((name,n,tuple(4*j for j in row)) for name,n,row in lef_ports(lef))
    first,rails=inspect(parent,'40391f10d9b5be3983e9f4114e2ea094bbee299565fde8912488cfc473d26bdd',pins)
    second,other=inspect(strip,'90e1e847b024de8fae62ace2cc7f4fc77ac751b742e7fc7d8be8f248586d5003',pins)
    assert rails==other and first['V8_sites']==second['V8_sites'] and first['V8_cuts_from_templates']==second['V8_cuts_from_templates']
    with (folder/'rails.csv').open('w',newline='') as f:
        wr=csv.writer(f,lineterminator='\n')
        wr.writerow('net y_local_nm y_channel_nm left_nm low_nm right_nm high_nm V8_sites'.split())
        for y,(net,rect) in sorted(rails.items()):
            assert all(i%4==0 for i in rect)
            wr.writerow([net,y//4,(y+offset)//4,*[i//4 for i in rect],108])
    doc=dict(lef_sha256=sha(lef),abstract_parent=first,with_strip=second,approved=False,full_merged_drc=False)
    (folder/'landings.json').write_text(json.dumps(doc,indent=1)+'\n')
if __name__=='__main__':main(*map(Path,sys.argv[1:]))
