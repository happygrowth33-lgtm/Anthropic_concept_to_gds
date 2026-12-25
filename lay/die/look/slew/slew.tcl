# Nets over the slew limit of a finished layout: driver, size, load, wire, number of pins
set l /OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/asap7sc7p5t
foreach f [list {*}[glob ${l}_{AO,OA,SIMPLE}_RVT_TT_nldm_211120.lib.gz] ${l}_INVBUF_RVT_TT_nldm_220122.lib.gz ${l}_SEQ_RVT_TT_nldm_220123.lib] { read_liberty $f }
set b /work/results/asap7/$::env(BLOCK)/base/6_final
read_db $b.odb; read_sdc $b.sdc; read_spef $b.spef; set_propagated_clock [all_clocks]
with_output_to_variable t { report_check_types -max_slew -violators }
set nets {}
foreach line [split $t \n] { if {[regexp {^\s*(\S+)/(\w+)\s+[\d.]+\s+([\d.]+)} $line -> i p s]} { set n [get_name [get_nets -of_objects [get_pins "$i/$p"]]]; dict lappend nets $n $s } }
foreach {n s} $nets {
  set net [[ord::get_db_block] findNet $n]; set d [$net getFirstOutput]
  set box [$net getTermBBox]; puts "NET $n | [expr {$d eq "NULL" ? "port" : "[[$d getInst] getName] [[[$d getInst] getMaster] getName]"}] | pins [$net getTermCount] over [llength $s], worst [lindex [lsort -real -decreasing $s] 0] ps | box [expr {[$box dx]/4000.}] x [expr {[$box dy]/4000.}] um | cap [format %.1f [expr {[$net getTotalCapacitance] * 1e3 / 1e3}]]"
}
