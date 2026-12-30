"""Read the two-bank GDS independently. SRAM internal detail is intentionally abstract."""
import json,re,sys
from collections import Counter
from pathlib import Path
import klayout.db as kdb
base=Path(sys.argv[1])
expected=Counter()
via_count=Counter()
ram_sites=Counter()
macros={'ram2p_16x128':5616,'ram2p_16x73':5616,'ram2p_16x74':5616,'ram2p_32x128':10800}
via_re=re.compile(r'\) ((?:VIA[0-9]|v7_bars_|via[0-9])\w*)')
with (base/'6_final.def').open() as f:
    for row in f:
        if row.startswith('UNITS DISTANCE MICRONS '):units=int(row.split()[3])
        if row.startswith('DIEAREA '):die=list(map(int,re.findall(r'\d+',row)))
        if row.startswith('COMPONENTS '):
            count=int(row.split()[1])
            break
    for row in f:
        if row.startswith('END COMPONENTS'):break
        if not row.startswith('    - '):continue
        name=row.split()[2]
        expected[name]+=1
        if name in macros:
            xy=re.search(r'\+ FIXED \( (\d+) (\d+) \) (N|FN) ;',row)
            assert xy,row
            u,v=int(xy[1]),int(xy[2])
            flipped=xy[3]=='FN'
            ram_sites[(name,u+macros[name]*int(flipped),v,flipped)]+=1
    for row in f:
        for name in via_re.findall(row):via_count['VIA_'+name]+=1
assert sum(expected.values())==count==65916 and units==1000 and die==[0,0,243648,64800]
assert len(ram_sites)==24 and sum(k[-1] for k in ram_sites)==4
assert sum(via_count.values())>=291290
layout=kdb.Layout()
layout.read(str(base/'6_final.gds'))
top=layout.top_cell()
assert top and top.name=='npu_hbm_end'
actual=Counter()
cuts=Counter()
measured=Counter()
for inst in top.each_inst():
    num=max(1,inst.na)*max(1,inst.nb)
    name=inst.cell.name
    if name in via_count:
        cuts[name]+=num
        continue
    actual[name]+=num
    if name in macros:
        assert num==1 and not inst.is_complex()
        tr=inst.trans
        mirrored=tr.is_mirror()
        assert tr.angle==(2 if mirrored else 0)
        dx,dy=[i*units*layout.dbu for i in [tr.disp.x,tr.disp.y]]
        assert abs(round(dx)-dx)<1e-6 and abs(round(dy)-dy)<1e-6
        measured[(name,round(dx),round(dy),mirrored)]+=1
print('GDS_DEF_COUNTS',sum(actual.values()),sum(expected.values()),sum(cuts.values()),sum(via_count.values()),len(measured))
assert actual==expected,(actual-expected,expected-actual)
assert via_count==cuts,(via_count-cuts,cuts-via_count)
assert measured==ram_sites,(measured-ram_sites,ram_sites-measured)
bb=top.dbbox()
box=[bb.left,bb.bottom,bb.right,bb.top]
assert all(abs(u/units-v)<1e-6 for u,v in zip(die,box)),box
result=dict(top=top.name,dbu_um=layout.dbu,bbox_um=box,def_components=count,gds_components=sum(actual.values()),
            gds_via_references=sum(cuts.values()),def_via_references=sum(via_count.values()),
            via_counts=dict(sorted(cuts.items())),component_counts=dict(sorted(actual.items())),
            srams=len(measured),mirrored=4,ram_origins_nm=sorted(measured),approved=False,
            scope='Hierarchy, dimensions, counts per master, SRAM origins and orientations. SRAM cell internals are abstract.')
Path(sys.argv[2]).write_text(json.dumps(result,indent=2)+'\n')
print('HBM_GEOMETRY_OK',len(measured),sum(actual.values()),sum(cuts.values()))
