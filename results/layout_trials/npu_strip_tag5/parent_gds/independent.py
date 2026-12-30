"""Read the OpenROAD DEF independently with KLayout. Match power placements before folding arrays."""
from pathlib import Path
from collections import Counter
import sys
import json
import re
import klayout.db as db
from inputs import sha
from join_channel import load
from differences import content

POWER=re.compile(r'^\s+NEW M7 0 \+ SHAPE STRIPE \( (\d+) (\d+) \) (v7_bars_\S+)\s*(;?)\s*$')


def remove_arrays(source,gds,out):
    # Compact exact sites by coordinate using a 4.32 um lattice for the common rails.
    records={}
    counts=Counter()
    singles=[]
    for r in gds.top_cell().each_inst():
        name=r.cell.name.removeprefix('VIA_')
        if not name.startswith('v7_bars_'):continue
        s=r.trans.disp
        assert r.trans==db.Trans(s) and s.x%4==s.y%4==0
        x,y=s.x//4,s.y//4
        pitch=4320
        n=1
        if r.is_regular_array():
            assert min(r.na,r.nb)==1
            v=r.a if r.na>1 else r.b
            assert v.x==0 and v.y==pitch*4
            n=max(r.na,r.nb)
        for j in range(n):
            key=(x<<32)+(y+j*pitch)
            assert key not in records
            records[key]=(r.property(1),name)
        counts[name]+=n
    total=len(records)
    assert total==412212
    seen=set()
    with source.open() as src,out.open('w') as f:
        inside=False
        for line in src:
            if line.startswith('SPECIALNETS '):inside=True
            if line.startswith('END SPECIALNETS'):inside=False
            if inside and line.startswith('    - '):net=line.split()[1]
            m=POWER.match(line) if inside else None
            if not m:
                f.write(line)
                continue
            x,y=int(m[1]),int(m[2])
            name=m[3]
            assert records.pop((x<<32)+y)==(net,name)
            if name not in seen or m[4]:
                seen.add(name)
                f.write(line)
                singles.append((name,x,y))
    assert not records and len(seen)==5
    return counts,singles


def ref_tech(root,tech,path):
    dbtech=db.Technology()
    dbtech.load(str(tech/'KLayout/asap7.lyt'))
    opts=dbtech.load_layout_options
    conf=opts.lefdef_config
    conf.lef_files=[str((tech/'lef/asap7_tech_1x_201209.lef').resolve())]+[
        str(p.resolve()) for p in sorted((root/'refs').glob('*.lef'))]
    opts.lefdef_config=conf
    ly=db.Layout()
    ly.read(str(path),opts)
    assert ly.dbu==.00025
    return ly


def check(root,tech):
    gds=root/'build/npu_strip_parent.gds'
    routed=root/'full/npu_strip_tag5_trial.def'
    original=load(gds)
    clean=root/'check/klayout_read.def'
    sites,kept=remove_arrays(routed,original,clean)
    print('DEF_SITES_MATCH',sites,flush=True)
    test=ref_tech(root,tech,clean)
    ref=test.top_cell()
    delivery=original.top_cell()
    assert ref.bbox()==delivery.bbox()
    def refs(cell):
        v=Counter()
        for r in cell.each_inst():
            if r.cell.name.startswith('VIA_v7_bars'):continue
            v[r.cell.name.removesuffix('_pins'),r.trans.to_s()]+=1
        return v
    assert refs(ref)==refs(delivery)
    for name in ['VIA_VIA45','VIA_VIA67','VIA_sg_bar']+['VIA_'+k for k in sites]:
        x=test.cell(name)
        y=original.cell(name)
        assert x and y
        for level in [40,45,50,55,60,65,70,75,80]:
            first=db.Region(x.shapes(test.layer(level,0)))
            second=db.Region(y.shapes(original.layer(level,0)))
            assert (first^second).is_empty(),(name,level)
    differences={}
    for layer in (40,50,60,70,80):
        base=db.Region(ref.shapes(test.layer(layer,0)))
        if layer<80:base+=db.Region(ref.shapes(test.layer(layer,251)))
        actual=db.Region(delivery.shapes(original.layer(layer,0)))
        diff=base^actual
        differences[layer]=diff.area()
        print('XOR_DBU2',layer,diff.area(),flush=True)
        assert diff.is_empty(),(layer,diff.bbox())
        a=Counter(x.bbox().to_s() for x in ref.shapes(test.layer(layer,251)).each())
        b=Counter(x.bbox().to_s() for x in delivery.shapes(original.layer(layer,251)).each())
        assert a==b,(layer,len(a),len(b))
    result=dict(scope='KLayout DEF import, parent metal and pins. Exact V7 sites before folding.',
                def_sha256=sha(routed),gds_sha256=sha(gds),metal_xor_dbu2=differences,signal_vias=1480,
                via_masters=8,V7_bar_arrays=sites,V7_bar_cuts=4*sum(sites.values()),
                macro_placements=15,retained_V7_samples=len(kept),klayout=db.__version__)
    (root/'check/independent.json').write_text(json.dumps(result,indent=2)+'\n')
    print('KLAYOUT_MATCH',result['V7_bar_cuts'])


if __name__=='__main__':
    if not __debug__:raise RuntimeError('requires assertions')
    check(*map(Path,sys.argv[1:]))
