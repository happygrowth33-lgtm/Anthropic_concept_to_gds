"""Independent read of the clock trial stream. Compare every macro origin in physical units."""
from pathlib import Path
import re,sys,json
import klayout.db as kdb
from collections import Counter
folder=Path(sys.argv[1])
lay=kdb.Layout()
lay.read(str(folder/'6_final.gds'))
top=lay.top_cell()
assert top.name=='npu_flash_end'
names={'npu_rd_lane','npu_link_host','ucie_adapter_wrap'}
ref=[]
def_cells,def_vias,gds_cells,gds_vias=(Counter() for _ in range(4))
via_use=re.compile(r'\) ((?:VIA[0-9]|v7_bars_|via[0-9])\w*)')
sites=0
with (folder/'6_final.def').open() as f:
    for line in f:
        if line.startswith('UNITS DISTANCE MICRONS '):db=int(line.split()[3])
        if line.startswith('DIEAREA '):die=list(map(int,re.findall(r'\d+',line)))
        if line.startswith('COMPONENTS '):sites=int(line.split()[1])
        if line.startswith('END COMPONENTS'):break
        if sites and line.lstrip().startswith('- '):
            def_cells[line.split()[2]]+=1
        if sites and any((' '+n+' ') in line for n in names):
            match=re.search(r'- (\S+) (\S+) \+ FIXED \( (\d+) (\d+) \) N ;',line)
            assert match,line
            label,name,x,y=match.groups()
            ref.append((name,int(x)/db,int(y)/db))
    for line in f:
        for v in via_use.findall(line):
            def_vias['VIA_'+v]+=1
assert sum(def_cells.values())==sites and def_vias
assert len(ref)==6 and db==1000 and sites==358597 and die==[0,0,649728,1346544]
actual=[]
instances=0
for inst in top.each_inst():
    count=max(1,inst.na)*max(1,inst.nb)
    name=inst.cell.name
    if name in def_vias:
        gds_vias[name]+=count
        continue
    instances+=count
    gds_cells[name]+=count
    if name not in names:continue
    assert count==1 and not inst.is_complex() and inst.trans.rot==0
    pt=inst.trans.disp
    actual.append((name,pt.x*lay.dbu,pt.y*lay.dbu))
box=top.dbbox()
print('STREAM_READ',top.name,lay.dbu,instances,sites,lay.cells(),box,flush=True)
print('CHILD_ORIGINS',sorted(actual),flush=True)
assert len(actual)==len(ref)==6
errors=[]
for a,b in zip(sorted(ref),sorted(actual)):
    assert a[0]==b[0]
    errors.append(max(abs(a[i]-b[i]) for i in (1,2)))
assert max(errors)<1e-6
assert gds_cells==def_cells, (gds_cells-def_cells,def_cells-gds_cells)
assert gds_vias==def_vias, (gds_vias-def_vias,def_vias-gds_vias)
assert instances==sites and sum(gds_vias.values())==558362
print('VERIFIED_REFERENCES',len(def_cells),sum(gds_vias.values()),len(gds_vias))
assert abs(box.width()-die[2]/db)<1e-6 and abs(box.height()-die[3]/db)<1e-6 and abs(box.left)+abs(box.bottom)<1e-6
table=dict(top=top.name,dbu_um=lay.dbu,def_dbu_um=1/db,cells=lay.cells(),
    bbox_um=[box.left,box.bottom,box.right,box.top],def_die_um=[v/db for v in die],
    def_components=sites,gds_instances=instances,gds_via_references=sum(gds_vias.values()),
    component_counts_by_master=dict(sorted(gds_cells.items())),via_counts_by_master=dict(sorted(gds_vias.items())),macros_um=sorted(actual),
    maximum_origin_difference_um=round(max(errors),8),scope='Hierarchy, units, counts and all six macro locations. No connectivity or DRC claim.')
Path(sys.argv[2]).write_text(json.dumps(table,indent=2)+'\n')
print('GEOMETRY_VERIFIED',len(actual),instances)
