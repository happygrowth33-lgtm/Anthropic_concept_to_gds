source /OpenROAD-flow-scripts/flow/platforms/asap7/liberty_suppressions.tcl
read_liberty /work/objects/binary_libs/asap7/asap7sc7p5t_AO_RVT_TT_nldm_211120@4181747-1797541141-fbb2a041.blib
read_liberty /work/objects/binary_libs/asap7/asap7sc7p5t_INVBUF_RVT_TT_nldm_220122@69356-1797541141-fbb2a041.blib
read_liberty /work/objects/binary_libs/asap7/asap7sc7p5t_OA_RVT_TT_nldm_211120@3765433-1797541141-fbb2a041.blib
read_liberty /work/objects/binary_libs/asap7/asap7sc7p5t_SEQ_RVT_TT_nldm_220123@1512690-1797541141-fbb2a041.blib
read_liberty /work/objects/binary_libs/asap7/asap7sc7p5t_SIMPLE_RVT_TT_nldm_211120@446864-1797541141-fbb2a041.blib
read_liberty /work/objects/binary_libs/asap7/hbf_rd_port_typ@1480829-1798209502-fa192f4c.blib
read_liberty /work/objects/binary_libs/asap7/hbf_rd_dir_typ@361112-1798205425-2ccc880b.blib
read_liberty /work/objects/binary_libs/asap7/hbf_ecc_dec_typ@952496-1798234316-7ab8065b.blib
read_liberty /work/objects/binary_libs/asap7/ram2p_2048x129_TT@3711-1798293439-14cfb3a4.blib
read_liberty /work/objects/binary_libs/asap7/ram2p_4096x27_TT@3704-1798293439-14cfb3a4.blib
read_liberty /work/objects/binary_libs/asap7/ram2p_512x32m_TT@4088-1798293439-14cfb3a4.blib
read_db /tmp/legal.odb
set b [ord::get_db_block]
if {[$b getName] ne "hbf_rd_core" || [llength [$b getInsts]]!=169254 || [llength [$b getNets]]!=122563 || [llength [$b getBTerms]]!=6829} {error "wrong checkpoint"}
puts "SCOPE [$b getName] [llength [$b getInsts]] [llength [$b getNets]]"
read_sdc /tmp/constraints.sdc
if {abs([get_property [get_clocks clk] period]-1000)>0.01} {error "clock mismatch"}
source /tmp/model.tcl
set_routing_layers -signal M2-M7 -clock M4-M7
foreach {l expected} {M2 0.475 M3 0.425 M4 0.125 M5 0.125 M6 0.125 M7 0.125} {
 set adj [[[ord::get_db_tech] findLayer $l] getLayerAdjustment]
 puts "DERATE $l $adj"
 if {abs($adj-$expected)>0.0001} {error "unexpected capacity $l $adj"}
}
check_placement -placeable -verbose
puts "ROUTE_CHECKPOINT_OK"
puts "ACCESS_START [clock seconds]"
pin_access
puts "ACCESS_DONE [clock seconds]"
global_route -congestion_report_file /work/congestion.rpt -congestion_iterations 10 -congestion_report_iter_step 5 -verbose -resistance_aware -use_cugr
puts "ROUTE_DONE [clock seconds]"
check_placement -placeable -verbose
write_guides /work/route.guide
write_db /work/after.odb
puts "GUIDES_SAVED [clock seconds]"
if {[has_congestion]} {report_congestion}
set_propagated_clock [get_clocks clk]
estimate_parasitics -global_routing
report_checks -path_delay max -format full_clock_expanded -digits 3 -group_path_count 3
report_checks -path_delay min -format full_clock_expanded -digits 3 -group_path_count 3
report_worst_slack -max -digits 3
report_worst_slack -min -digits 3
report_tns -digits 3
puts "MEASURED_TT"
