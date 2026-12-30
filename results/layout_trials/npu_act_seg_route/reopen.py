"""Read the generated stream anew with KLayout and record hierarchy, units and SRAM geometry."""
import json,sys,hashlib
import klayout.db as db
from pathlib import Path
gds=Path(sys.argv[1]); chip=db.Layout();chip.read(str(gds));top,=chip.top_cells()
assert top.name=='npu_act_seg'
d=chip.dbu
cells=list(chip.each_cell())
rams=[cell for cell in cells if 'ram2p' in cell.name.lower()]
direct=[i for i in top.each_inst() if i.cell.name.lower().startswith('ram2p')]
box=top.bbox()
def geom(c):
 return {'name':c.name,'area_bbox_um2':float(c.bbox().area())*d*d,
         'children':sum(1 for i in c.each_inst()),
         'layer_shape_counts':{str(chip.get_info(j)):int(c.shapes(j).size()) for j in chip.layer_indexes() if not c.shapes(j).is_empty()}}
result=dict(top=top.name,dbu_um=d,cells=len(cells),bbox_um=[round(z*d,6) for z in (box.left,box.bottom,box.right,box.top)],
            direct_sram_count=sum(max(1,i.na)*max(1,i.nb) for i in direct),sram_views=[geom(c) for c in rams],
            sha256=hashlib.sha256(gds.read_bytes()).hexdigest(),
            scope='Reopened for stream and hierarchy checks. No transistor-level SRAM claim or signoff.')
print(json.dumps(result)[:440],flush=True)
Path(sys.argv[2]).write_text(json.dumps(result,indent=2)+'\n')
