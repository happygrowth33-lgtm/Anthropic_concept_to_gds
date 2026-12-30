set lib /OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/asap7sc7p5t
source /OpenROAD-flow-scripts/flow/platforms/asap7/liberty_suppressions.tcl
foreach path [list {*}[glob ${lib}_{AO,OA,SIMPLE}_RVT_TT_nldm_211120.lib.gz] ${lib}_INVBUF_RVT_TT_nldm_220122.lib.gz ${lib}_SEQ_RVT_TT_nldm_220123.lib] {read_liberty $path}
read_liberty /rams/ram2p_1024x72_TT.lib
