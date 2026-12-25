# Set-up at the pins of a run after the clock tree (estimated wires) or finished (SPEF=...): worst slack from and to every bus or pin that
# matches PORTS, and the worst path of each group in FULL.   docker: ODB SDC [SPEF] PORTS FULL ; edge.sh <run> does it
set l /OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/asap7sc7p5t
foreach f [list {*}[glob ${l}_{AO,OA,SIMPLE}_RVT_TT_nldm_211120.lib.gz] ${l}_INVBUF_RVT_TT_nldm_220122.lib.gz ${l}_SEQ_RVT_TT_nldm_220123.lib] { read_liberty $f }
foreach f [glob -nocomplain /rams/*_TT.lib] { read_liberty $f }
read_db $::env(ODB); read_sdc $::env(SDC); set_propagated_clock [get_clocks clk]
if {[info exists ::env(SPEF)]} { read_spef $::env(SPEF) } else { source /OpenROAD-flow-scripts/flow/platforms/asap7/setRC.tcl; estimate_parasitics -placement }
puts "EDGE register to register, worst slack [format %.1f [get_property [lindex [find_timing_paths -from [all_registers -clock_pins] -to [all_registers -data_pins] -path_delay max] 0] slack]] ps"
foreach p [get_ports $::env(PORTS)] {
  set n [regsub {\[.*} [get_full_name $p] ""]; if {$n in {clk rst_n}} continue
  lappend bus([expr {[string match in* [get_property $p direction]]}],$n) $p
}
foreach k [array names bus] {                                       ;# one search for a whole bus, that is what makes it fast
  lassign [split $k ,] in n
  set q [lindex [expr {$in ? [find_timing_paths -from $bus($k) -path_delay max] : [find_timing_paths -to $bus($k) -path_delay max]}] 0]
  if {$q ne ""} { set worst($n) [list [get_property $q slack] [get_full_name [get_property $q [expr {$in ? "startpoint" : "endpoint"}]]] $in] }
}
foreach n [lsort [array names worst]] { puts "EDGE [expr {[lindex $worst($n) 2] ? {from} : {to  }}] $n [format %.1f [lindex $worst($n) 0]] ps ([lindex $worst($n) 1])" }
foreach p $::env(FULL) { puts "PATH $p"; if {[string match in* [get_property [get_ports $p] direction]]} { report_checks -from [get_ports $p] -path_delay max -fields {net fanout slew} -format full_clock } else { report_checks -to [get_ports $p] -path_delay max -fields {net fanout slew} -format full_clock } }
