# What the extraction will say, before the detailed routing: the wires of global routing with FACT times the capacitance of setRC.tcl (side by side 0.25 fF/um and more
# are extracted in place of 0.16 to 0.18). STAGE=5_1_grt.odb
source $::env(SCRIPTS_DIR)/load.tcl
load_stage_input $::env(STAGE)
set block [ord::get_db_block]; set u [$block getDbUnitsPerMicron]
foreach f $::env(FACT) {
  foreach {l r c} {M2 2.97127E-02 1.74942E-01 M3 3.12870E-02 1.55554E-01 M4 1.80365E-02 1.78475E-01 M5 1.89935E-02 1.64264E-01 M6 1.18796E-02 1.87426E-01 M7 1.25096E-02 1.62979E-01} {
    set_layer_rc -layer $l -resistance $r -capacitance [expr {$c * $f}]
  }
  estimate_parasitics -global_routing
  with_output_to_variable t { report_check_types -max_slew -violators -digits 1 }
  set n 0; set worst {}
  foreach line [split $t \n] {
    if {![regexp {^(\S+)\s+([\d.]+)\s+([\d.]+)\s+(-[\d.]+) \(VIOLATED\)} $line -> pin limit value slack]} { continue }
    incr n; if {$n <= [expr {[info exists ::env(SHOW)] ? $::env(SHOW) : 6}]} { lappend worst "$pin $value" }
  }
  puts "RESULT factor $f: slews over the limit $n, set-up [format %.1f [worst_slack -max]], hold [format %.1f [worst_slack -min]]; $worst"
}
exit
