# Paired sensitivity check at a fixed virtual I/O clock, using the stored balanced CTS databases.
set plat /OpenROAD-flow-scripts/flow/platforms/asap7
set l $plat/lib/NLDM/asap7sc7p5t
set c $::env(CORNER)
if {$c ni {TT FF SS}} {error "wrong corner"}
source $plat/liberty_suppressions.tcl
foreach kind {AO OA SIMPLE INVBUF SEQ} {
  set suffix [dict get {AO 211120.lib.gz OA 211120.lib.gz SIMPLE 211120.lib.gz INVBUF 220122.lib.gz SEQ 220123.lib} $kind]
  set f [glob [format "%s_%s_RVT_%s_nldm_%s" $l $kind $c $suffix]]
  if {[llength $f]!=1} {error "ambiguous liberty"}
  read_liberty [lindex $f 0]
}
set rams [glob /rams/*_$c.lib]
if {[llength $rams]!=4} {error "wrong SRAM count"}
foreach lib [lsort $rams] {read_liberty $lib}
read_db /tmp/input/4_cts.odb
set db [ord::get_db_block]
if {[$db getName] ne "npu_hbm_end" || [llength [$db getBTerms]]!=10058} {error "wrong block"}
read_sdc /tmp/input/4_cts.sdc
source $plat/setRC.tcl
estimate_parasitics -placement
foreach delay $::env(IO_LATENCIES) {
 set_clock_latency $delay [get_clocks io]
 puts "PAIR_REPORT $c $delay"
 foreach t {max min} {
  report_worst_slack -$t -digits 4
  report_tns -$t -digits 4
  report_checks -path_delay $t -sort_by_slack -group_path_count 1 -digits 4
 }
 puts "END_REPORT $c $delay"
}
puts "COMPLETE_PAIR $c"
