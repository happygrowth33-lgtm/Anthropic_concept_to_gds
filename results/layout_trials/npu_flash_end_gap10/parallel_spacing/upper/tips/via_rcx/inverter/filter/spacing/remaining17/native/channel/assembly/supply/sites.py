"""Physical M8/M9 supply contacts in the integrated GDS. No voltage or load assumptions."""
from collections import Counter, defaultdict
import csv, gzip, hashlib, json, sys
from pathlib import Path
import klayout.db as db

if not __debug__:
    raise RuntimeError('checks required')

def box(shape):
    b=shape.bbox()
    assert shape.area()==b.area() and b.width()>0 and b.height()>0
    return b.left,b.bottom,b.right,b.top

def master(cell,layout):
    assert not list(cell.each_inst())
    def rects(n):
        return Counter(box(s) for s in cell.shapes(layout.layer(n,0)).each())
    cuts=rects(85)
    cols=sum(cuts.values())//5
    assert cols in (16,17)
    assert cuts==Counter((x-80,y-80,x+80,y+80)
              for y in range(-776,777,388) for x in range(-194*(cols-1),194*cols,388))
    w={16:3058,17:3200}[cols]
    assert rects(80)=={(-w,-960,w,960):1} and rects(90)=={(-w,-936,w,936):1}
    return w,5*cols

def run(gds,summary,railfile,out):
    joined=json.loads(summary.read_text())
    with gds.open('rb') as f:
        assert hashlib.file_digest(f,'sha256').hexdigest()==joined['sha256']
    lay=db.Layout()
    lm=db.LayerMap()
    for i,n in enumerate((80,85,90)):
        lm.map(db.LayerInfo(n,0),i)
    opts=db.LoadLayoutOptions()
    opts.set_layer_map(lm,False)
    lay.read(str(gds),opts)
    top=lay.top_cell()
    assert top.name==joined['top'] and lay.dbu==0.00025
    flash,=[i for i in top.each_inst() if i.cell.name=='npu_flash_end']
    dy=flash.trans.disp.y
    assert dy==6598848*4 and not flash.is_complex() and flash.trans==db.Trans(0,dy)
    pins=Counter((s.property(1),box(s)) for s in flash.cell.shapes(lay.layer(80,0)).each())
    rails={}
    with railfile.open() as f:
        for row in csv.DictReader(f):
            y=4*int(row['y_local_nm'])
            net=row['net']
            rect=tuple(4*int(row[k]) for k in ('left_nm','low_nm','right_nm','high_nm'))
            assert y+dy==4*int(row['y_channel_nm']) and y not in rails
            assert pins.pop((net,rect))==2 and rect[1:4:2]==(y-960,y+960)
            rails[y]=(net,rect)
    assert len(rails)==623 and pins=={('VDD',(418672,5384488,2191024,5386112)):1}
    stripes=defaultdict(dict)
    for s in top.shapes(lay.layer(90,0)).each():
        l,b,r,t=box(s)
        net=s.property(1)
        x=(l+r)//2
        assert r-l==6400 and x not in stripes[net]
        stripes[net][x]=(l,b,r,t)
    assert set(stripes)=={'VDD','VSS'}
    for name,first in [('VDD',4000),('VSS',1000)]:
        assert sorted(stripes[name])==[4*(first+i*6000) for i in range(108)]
    seen=defaultdict(set)
    per_net=Counter()
    ncuts=Counter()
    shifts=Counter()
    data=[]
    refs=[i for i in top.each_inst() if i.cell.name.startswith('VIA_via8_9_')]
    assert len(refs)==5
    for instance in refs:
        net=instance.property(1)
        assert not instance.is_complex() and instance.trans==db.Trans(instance.trans.disp)
        w,n=master(instance.cell,lay)
        for j in range(instance.nb):
            base=instance.trans.disp+j*instance.b
            for i in range(instance.na):
                x=base.x+i*instance.a.x
                y=base.y+i*instance.a.y-dy
                if y+960<0:
                    continue
                label,(l,b,r,t)=rails[y]
                assert label==net and l<=x-w<x+w<=r and b==y-960 and t==y+960
                center,=[k for k,(a,q,c,u) in stripes[net].items()
                         if a<=x-w<x+w<=c and q<=y+dy-936<y+dy+936<=u]
                assert center not in seen[y]
                assert x%4==y%4==center%4==0
                seen[y].add(center)
                per_net[net]+=1
                ncuts[net]+=n
                shifts[(x-center)//4]+=1
                data.append((net,x//4,y//4,(y+dy)//4,center//4,n))
    assert set(seen)==set(rails)
    for y in seen:
        assert seen[y]==set(stripes[rails[y][0]])
    assert per_net=={'VDD':33588,'VSS':33696} and ncuts=={'VDD':2854980,'VSS':2862600}
    assert shifts=={0:66972,35:312}
    table='net,x_nm,flash_y_nm,channel_y_nm,M9_x_nm,V8_cuts\n'
    table+=''.join(','.join(map(str,row))+'\n' for row in sorted(data,key=lambda row:(row[2],row[1])))
    raw=table.encode('ascii')
    out.mkdir(exist_ok=True)
    (out/'sites.csv.gz').write_bytes(gzip.compress(raw,compresslevel=6,mtime=0))
    assert gzip.decompress((out/'sites.csv.gz').read_bytes())==raw
    result=dict(gds=joined['sha256'],sites=per_net,cuts=ncuts,M8_rows=len(rails),M9_per_net=108,
                M9_same_net_pitch_nm=6000,M9_first_nm=dict(VSS=1000,VDD=4000),
                center_minus_M9_nm=shifts,source_csv_sha256=hashlib.sha256(raw).hexdigest(),
                exact_metal_enclosures=True,ir_drop=False,approved=False)
    (out/'sites.json').write_text(json.dumps(result,indent=2)+'\n')
    print('CONTACTS',result,flush=True)

if __name__=='__main__':
    run(*map(Path,sys.argv[1:]))
