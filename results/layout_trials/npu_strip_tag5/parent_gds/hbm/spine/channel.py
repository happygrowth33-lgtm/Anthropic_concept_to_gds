"""Independent KLayout hierarchy and M8/V8/M9 check on the merged stream."""
from pathlib import Path
from collections import Counter
import hashlib,json,sys
import klayout.db as db
if not __debug__:raise RuntimeError('Checks required')
gds,evidence,dest=map(Path,sys.argv[1:])
original=json.loads(evidence.read_text())
with gds.open('rb') as f:assert hashlib.file_digest(f,'sha256').hexdigest()==original['sha256']
layout=db.Layout();lm=db.LayerMap()
for i,n in enumerate([80,85,90,235]):lm.map(db.LayerInfo(n,0),i)
o=db.LoadLayoutOptions();o.set_layer_map(lm,False);layout.read(str(gds),o)
t=layout.top_cell()
assert t.name==original['top'] and layout.dbu==0.00025
assert layout.cell('npu_flash_end_pins') is None
assert layout.cell('npu_flash_end') is not None
assert layout.cell('npu_strip_hbm_spine_trial') is not None
print('READBACK',t.name,layout.cells(),t.bbox(),flush=True)
instances={a.cell.name:a for a in t.each_inst() if a.cell.name.startswith('npu_')}
assert set(instances)=={'npu_flash_end','npu_strip_hbm_spine_trial'}
flash=instances['npu_flash_end'];strip=instances['npu_strip_hbm_spine_trial']
assert flash.property(1)=='u_flash' and strip.property(1)=='u_strip'
assert flash.trans==db.Trans(0,6598848*4) and strip.trans==db.Trans()
assert t.bbox()==db.Box(0,0,649728*4,7945392*4)
assert t.shapes(layout.layer(90,0)).size()==216
assert flash.cell.shapes(layout.layer(80,0)).size()==1247
assert flash.cell.bbox(layout.layer(90,0)).empty() and flash.cell.bbox(layout.layer(85,0)).empty()
power=Counter()
arrays=0
for i in t.each_inst():
    if not i.cell.name.startswith('VIA_via8_9_'):continue
    power[i.property(1)]+=i.na*i.nb;arrays+=1
assert power==dict(VDD=198396,VSS=198612) and arrays==5
assert power.total()==original['V8_locations']
origins=Counter()
for i in flash.cell.each_inst():
    if i.cell.name in ('npu_rd_lane','npu_link_host','ucie_adapter_wrap'):origins[i.cell.name]+=1
    if i.cell.name=='ucie_adapter_wrap':
        assert i.trans==db.Trans(108432*4,1257984*4)
assert origins==dict(npu_rd_lane=4,npu_link_host=1,ucie_adapter_wrap=1)
counts=Counter(i.cell.name for i in strip.cell.each_inst() if i.cell.name.endswith('_pins'))
assert counts==original['remaining_placeholders']
assert sum(counts.values())==13
hbm,=[i for i in strip.cell.each_inst() if i.cell.name=='npu_hbm_end']
sp,=[i for i in strip.cell.each_inst() if i.cell.name=='npu_spine']
assert hbm.property(1)=='u_end' and sp.property(1)=='u_spine'
assert hbm.trans==db.Trans(20736,0) and sp.trans==db.Trans()
assert hbm.bbox()==db.Box(20736,0,995328,259200) and sp.bbox()==db.Box(0,0,20736,6594864*4)
for inst in [sp,hbm]:
    for layer in (80,85,90):
        assert inst.cell.bbox(layout.layer(layer,0)).empty()
assert layout.cell('npu_hbm_end_pins') is None and layout.cell('npu_spine_pins') is None
rams={}
for name in original['external_sram_instances']:
    cell=layout.cell(name)
    assert cell is not None and cell.is_empty()
    rams[name]=original['external_sram_instances'][name]
assert layout.cells()==original['structures']+len(rams)
assert len(rams)==6 and sum(rams.values())==56
result=dict(spine_origin_nm=[0,0],hbm_origin_nm=[5184,0],spine_and_hbm_above_M7_empty=True,top=t.name,sha256=original['sha256'],klayout=db.__version__,layers_read=[80,85,90,235],
    die_nm=[0,0,649728,7945392],flash_y_nm=6598848,strip_y_nm=0,flash_subblocks=origins,
    M8_top_shapes_in_flash=1247,V8_sites=power,M9_straps=216,strip_pin_only=counts,empty_sram_instances=rams,
    approved=False,full_drc=False)
dest.write_text(json.dumps(result,indent=1)+'\n')
print('READBACK_OK',power,origins)
