# Compare TT lane models on the same balanced CTS design.
set plat /OpenROAD-flow-scripts/flow/platforms/asap7
set lib $plat/lib/NLDM/asap7sc7p5t
source $plat/liberty_suppressions.tcl
foreach f [list {*}[glob ${lib}_{AO,OA,SIMPLE}_RVT_TT_nldm_211120.lib.gz] \
    ${lib}_INVBUF_RVT_TT_nldm_220122.lib.gz ${lib}_SEQ_RVT_TT_nldm_220123.lib] {read_liberty $f}
set variant $::env(LANE_VARIANT)
if {$variant ni {baseline r2}} {error "expected baseline or r2"}
foreach run $::env(CHILDREN) {
  set b [lindex [split [string map {_asap7_ /} $run] /] 0]
  set libfile [format "/tmp/runs/%s/views/%s_TT.lib" $run $b]
  if {$b eq "npu_rd_lane" && $variant eq "r2"} {set libfile /tmp/r2/npu_rd_lane_TT.lib}
  puts "END_MODEL $b $libfile"
  read_liberty $libfile
}
set home /tmp/runs/$::env(INPUT_RUN)/results/asap7/npu_flash_end/base
read_db $home/4_cts.odb
read_sdc $home/4_cts.sdc
source $plat/setRC.tcl
set block [ord::get_db_block]
set die [$block getDieArea]
if {[$block getName] ne "npu_flash_end" || [$die xMax]!=649728 || [$die yMax]!=1346544} {error "unexpected floorplan"}
# This CTS placement is already verified by probe.tcl. Recheck all four lane boxes here.
set lanes {}
foreach i [$block getInsts] {
 if {[[$i getMaster] getName] eq "npu_rd_lane"} {
  set bb [$i getBBox]
  if {[$bb yMin]!=77760 || [$bb yMax]!=1099008 || [$bb xMax]-[$bb xMin]!=158976} {error "changed lane box"}
  lappend lanes [$i getName]
 }
}
if {[llength $lanes]!=4} {error "missing lane"}
puts "END_LANES $lanes"
set_propagated_clock [get_clocks clk]
estimate_parasitics -placement
foreach d {max min} {
 puts "END_GROUP whole $d"
 report_worst_slack -$d -digits 4
 report_tns -$d -digits 4
 report_checks -path_delay $d -group_path_count 1 -digits 4 -sort_by_slack
 foreach name [lsort $lanes] {
   puts "END_GROUP $name $d"
   set cell {}
   foreach inst [get_cells *u_lane] {
    if {[string map {\\ {}} [get_full_name $inst]] eq [string map {\\ {}} $name]} {
     lappend cell $inst
    }
   }
   if {[llength $cell] != 1} {error "could not find $name"}
   report_checks -to $cell -path_delay $d -group_path_count 1 -digits 4 -sort_by_slack
 }
}
puts "END_STA_COMPLETE $variant"
