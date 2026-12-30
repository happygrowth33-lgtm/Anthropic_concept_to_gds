"""Verify the actual GDS supply graph and compare every expanded site to the full DEF."""
from collections import Counter,defaultdict
from pathlib import Path
import json
import sys
import klayout.db as db
from arrays import INPUT, sha


def box(s):
    b=s.bbox()
    assert b.area()==s.area() and b.width()>0 and b.height()>0
    return b.left,b.bottom,b.right,b.top


def template(c,ly):
    assert not list(c.each_inst())
    cols=16 if '_1530_' in c.name else 17
    w=3058 if cols==16 else 3200
    assert {ly.get_info(l).layer for l in ly.layer_indexes() if c.shapes(l).size()}=={80,85,90}
    assert [box(s) for s in c.shapes(ly.layer(80,0)).each()]==[(-w,-960,w,960)]
    assert [box(s) for s in c.shapes(ly.layer(90,0)).each()]==[(-w,-936,w,936)]
    # A single GDS unit is 0.25 nm. The narrow master has half-nm limits.
    cuts=Counter(box(s) for s in c.shapes(ly.layer(85,0)).each())
    assert cuts==Counter((x-80,y-80,x+80,y+80)
        for x in range(-194*(cols-1),194*cols,388) for y in range(-776,777,388))
    return w,cols*5


def power(ly,source):
    t=ly.top_cell()
    assert t.name=='npu_channel_parent_trial' and ly.dbu==0.00025
    assert sha(source)==INPUT
    assert all(not (ly.get_info(l).layer==75 and ly.get_info(l).datatype==0) for l in ly.layer_indexes())
    assert not t.shapes(ly.layer(80,0)).size() and not t.shapes(ly.layer(85,0)).size()
    stripes={}
    for s in t.shapes(ly.layer(90,0)).each():
        x,y,u,v=box(s)
        mid=(x+u)//2
        assert u-x==6400 and y==0 and v==7945290*4 and mid not in stripes
        stripes[mid]=s.property(1)
    assert sorted(stripes)==list(range(4000,649000*4,12000))
    assert all(a!=b for a,b in zip([stripes[x] for x in sorted(stripes)],[stripes[x] for x in sorted(stripes)[1:]]))
    terminals=defaultdict(set)
    for s in t.shapes(ly.layer(90,251)).each():terminals[s.property(1)].add(box(s))
    for supply in ['VDD','VSS']:
        full={(x-3200,0,x+3200,7945290*4) for x,k in stripes.items() if k==supply}
        assert len(full)==108 and full<=terminals[supply]
        assert terminals[supply]==full|{(l,b,r,160) for l,b,r,_ in full}
    rails={}
    refs=[]
    for a in t.each_inst():
        c=a.cell
        if c.name.endswith('_pins'):
            assert not list(c.each_inst())
            assert a.trans==db.Trans(0,4*(6598848 if c.name=='npu_flash_end_pins' else 0))
            for s in c.shapes(ly.layer(80,0)).each():
                x,y,u,v=box(s)
                mid=(y+v)//2+a.trans.disp.y
                assert v-y==1920 and mid not in rails and s.property(1) in ('VDD','VSS')
                rails[mid]=(s.property(1),x,u)
        elif c.name.startswith('VIA_via8'):
            refs.append(a)
        else:assert c.name in ('VIA_VIA56','VIA_VIA67')
    assert len(rails)==3676 and len(refs)==5
    ys=sorted(rails)
    assert min(b-a for a,b in zip(ys,ys[1:]))>=8640
    index={x:1<<i for i,x in enumerate(sorted(stripes))}
    target={s:sum(index[x] for x in stripes if stripes[x]==s) for s in ('VDD','VSS')}
    sites=defaultdict(int)
    hits=Counter()
    cuts=Counter()
    refsizes={}
    rows=[]
    for ref in refs:
        width,n=template(ref.cell,ly)
        refsizes[ref.cell.name]=(width,n)
        net=ref.property(1)
        tr=ref.trans
        assert tr==db.Trans(tr.disp) and not ref.is_complex()
        upper=ref.cell.name.removeprefix('VIA_')
        rows.append([net,upper,tr.disp.x,tr.disp.y,ref.na,ref.nb,ref.a.x,ref.a.y,ref.b.x,ref.b.y])
        for i in range(ref.na):
            base_x=tr.disp.x+i*ref.a.x
            base_y=tr.disp.y+i*ref.a.y
            for j in range(ref.nb):
                x,y=base_x+j*ref.b.x,base_y+j*ref.b.y
                k,left,right=rails[y]
                center=4000+12000*((x-4000+6000)//12000)
                assert k==net==stripes[center]
                assert left<=x-width<x+width<=right
                assert center-3200<=x-width<x+width<=center+3200
                assert 0<=y-936<y+936<=7945290*4
                # Track every actual GDS site, independently of the input array plan.
                bit=index[center]
                assert not sites[y]&bit
                sites[y]|=bit
                hits[net]+=1
                cuts[net]+=n
                assert x==center+(140 if width==3058 else 0)
                assert (width==3058)==(center==4000 and y>6598848*4)
    assert sum(hits.values())==397008, f"missing arrays {397008-sum(hits.values())}"
    assert sum(cuts.values())==33744120
    # This proves a complete bipartite graph for each supply. No missing,
    # duplicate or opposite-polarity intersections are allowed.
    assert all(sites[y]==target[k] for y,(k,_,_) in rails.items())
    full_counts=Counter()
    active=False
    with source.open() as f:
        for line in f:
            if line.startswith('SPECIALNETS '):active=True
            if line.startswith('END SPECIALNETS'):break
            if not active:continue
            if line.startswith('    - '):net=line.split()[1]
            if ' SHAPE STRIPE ' not in line or ' M8 0 ' not in line:continue
            item=line.split()
            x,y=4*int(item[-4]),4*int(item[-3])
            name='VIA_'+item[-1]
            w,n=refsizes[name]
            mid=x-(140 if w==3058 else 0)
            assert (w==3058)==(mid==4000 and y>6598848*4)
            assert net==rails[y][0]==stripes[mid] and sites[y]&index[mid]
            sites[y]^=index[mid]
            full_counts[net]+=1
    assert not any(sites.values()) and full_counts==hits
    return dict(scope='Parent GDS and LEF terminal metal. Power topology only.',
                rows_M8=len(rails),straps_M9=len(stripes),sites=dict(hits),cuts=dict(cuts),
                via_masters={k:dict(width_nm=v[0]/2,cuts=v[1]) for k,v in refsizes.items()},
                gds_array_references=sorted(rows),different_from_def=0,
                opposite_supply_connections=0,missing_crossings=0,duplicate_crossings=0,
                components={'VDD':1,'VSS':1},pitch_nm=97,cut_nm=40)


if __name__=='__main__':
    if not __debug__:raise RuntimeError('enable assertions')
    work,src=map(Path,sys.argv[1:3])
    stream=work/'npu_channel_parent.gds'
    assert sha(stream)==json.loads((work/'stream.json').read_text())['sha256']
    ly=db.Layout()
    ly.read(str(stream))
    report=power(ly,src)
    report['gds_sha256']=sha(stream)
    (work/'power.json').write_text(json.dumps(report,indent=2)+'\n')
    print('CHANNEL_POWER_OK',report['sites'],report['cuts'])
