# Paired TT placement timing estimates, using identical clock trees and SDC.
set plat /OpenROAD-flow-scripts/flow/platforms/asap7
set lib $plat/lib/NLDM/asap7sc7p5t
source $plat/liberty_suppressions.tcl
foreach f [list {*}[glob ${lib}_{AO,OA,SIMPLE}_RVT_TT_nldm_211120.lib.gz] \
    ${lib}_INVBUF_RVT_TT_nldm_220122.lib.gz ${lib}_SEQ_RVT_TT_nldm_220123.lib] {read_liberty $f}
foreach run $::env(CHILDREN) {
  set b [lindex [split [string map {_asap7_ /} $run] /] 0]
  if {$b eq "weight_stage_ctl" && [info exists ::env(GATHER_WEIGHT)]} {set run $::env(GATHER_WEIGHT)}
  if {[info exists ::env(GATHER_VIEWS)]} {
    set libfile /tmp/runs/$run/views/${b}_TT.lib
  } else {
    set libfile /tmp/runs/$run/results/asap7/$b/base/${b}_typ.lib
  }
  puts "GATHER_MODEL $libfile"
  read_liberty $libfile
}
set home /tmp/runs/$::env(INPUT_RUN)/results/asap7/npu_mid_core/base
read_db /tmp/fixed/full.odb
read_sdc $home/4_cts.sdc
source $plat/setRC.tcl
set block [ord::get_db_block]
set die [$block getDieArea]
if {[$block getName] ne "npu_mid_core" || [$die xMax]!=641952 || [$die yMax]!=134784} {error "unexpected floorplan"}
if {[info exists ::env(GATHER_DRIVE)]} {source /tmp/trial/gather_drive.tcl}
set_propagated_clock [get_clocks clk]
estimate_parasitics -placement
set fp [open /tmp/trial/gather/gather_moves.tsv r]
gets $fp header
set targets {}
while {[gets $fp line]>=0} {
 if {$line eq ""} {continue}
 lassign [split $line "\t"] id x y X Y orient master bit
 set pin [get_pins $id/Y]
 if {[llength $pin]!=1} {error "missing pin $id/Y"}
 lappend targets [lindex $pin 0]
}
close $fp
puts "GATHER_TARGETS [llength $targets]"
foreach d {max min} {
 puts "GATHER_GROUP whole $d"
 report_worst_slack -$d -digits 4
 report_tns -$d -digits 4
 report_checks -path_delay $d -group_path_count 1 -digits 4 -sort_by_slack
 puts "GATHER_GROUP outputs $d"
 report_checks -through $targets -path_delay $d -group_path_count 1 -digits 4 -sort_by_slack -fields {capacitance slew fanout net}
}
puts "GATHER_STA_COMPLETE"
