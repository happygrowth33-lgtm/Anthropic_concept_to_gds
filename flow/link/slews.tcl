# nets above the slew or capacitance limit at a stage of the flow: worst, limit, pins above it, pins of the net, clock gates among them, driver, name
set l /OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/asap7sc7p5t
foreach f [concat [glob ${l}_{AO,OA,SIMPLE}_RVT_TT_nldm_211120.lib.gz] ${l}_INVBUF_RVT_TT_nldm_220122.lib.gz ${l}_SEQ_RVT_TT_nldm_220123.lib [glob -nocomplain /rams/*_TT.lib]] { read_liberty $f }
set r /work/results/asap7/$::env(BLOCK)/base/$::env(STAGE)
read_db $r.odb
read_sdc $r.sdc
source /OpenROAD-flow-scripts/flow/platforms/asap7/setRC.tcl
set_propagated_clock [get_clocks clk]
if {[info exists ::env(SPEF)]} { read_spef $r.spef } else { estimate_parasitics -placement }
report_check_types -max_slew -max_capacitance -violators -format end -digits 1 > /tmp/v
set f [open /tmp/v]; while {[gets $f x] >= 0} {
  if {![regexp {^(\S+)\s+([\d.]+)\s+([\d.]+)\s+(-[\d.]+)} $x -> pin lim val sl]} continue
  set q [get_pins -quiet $pin]; if {$q eq ""} { set net [get_nets -quiet $pin] } else { set net [get_nets -of_objects $q] }
  if {$net eq ""} { puts "PORT $x"; continue }
  set n [get_property $net full_name]; incr c($n); if {![info exists w($n)] || $val > $w($n)} { set w($n) $val; set lm($n) $lim }
}
foreach n [array names c] {
  set d [get_pins -quiet -of_objects [get_nets $n] -filter direction==output]
  set cell [expr {$d eq "" ? "port" : [get_property [get_cells -of_objects [lindex $d 0]] ref_name]}]
  set g 0
  foreach p [get_pins -quiet -of_objects [get_nets $n] -filter direction==input] { if {[string match ICG* [get_property [get_cells -of_objects $p] ref_name]]} { incr g } }
  puts "NET $w($n) $lm($n) $c($n) [llength [get_pins -of_objects [get_nets $n]]] $g $cell $n"
}
exit
