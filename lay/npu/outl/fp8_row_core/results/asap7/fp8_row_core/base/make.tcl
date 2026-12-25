suppress_message STA 1212; suppress_message STA 1173
set l /OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/asap7sc7p5t
foreach f [list {*}[glob ${l}_{AO,OA,SIMPLE}_RVT_TT_nldm_211120.lib.gz] ${l}_INVBUF_RVT_TT_nldm_220122.lib.gz ${l}_SEQ_RVT_TT_nldm_220123.lib] { read_liberty $f }
read_db /work/4_cts.odb; read_sdc /work/4_cts.sdc
source /OpenROAD-flow-scripts/flow/platforms/asap7/setRC.tcl; estimate_parasitics -placement
write_abstract_lef -bloat_occupied_layers /o/fp8_row_core.lef
write_timing_model -library_name fp8_row_core /o/fp8_row_core_typ.lib
