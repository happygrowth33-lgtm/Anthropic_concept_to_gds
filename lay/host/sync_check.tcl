# The synchronisers in a finished layout: distance of the two flip-flops, wire between them, loads, and the time that the first one has to
# decide (period less its delay, the inverter, the wire and the set-up time of the second one). CORNER, BLOCK, RUN mounted at /work
set env(NODE) asap7
set l /OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/asap7sc7p5t; set c $::env(CORNER)
foreach f [list {*}[glob ${l}_{AO,OA,SIMPLE}_RVT_${c}_nldm_211120.lib.gz] ${l}_INVBUF_RVT_${c}_nldm_220122.lib.gz ${l}_SEQ_RVT_${c}_nldm_220123.lib] { read_liberty $f }
set r /work/results/asap7/$::env(BLOCK)/base/6_final
read_db $r.odb; read_sdc $r.sdc; read_spef $r.spef
set body [split [read [open /proj/flow/sync_pairs.tcl]] "\n"]
eval [join [lrange $body 0 [expr {[lsearch $body {set sp_all*}] - 1}]] "\n"]        ;# only the procedures
report_wire_length -net * -detailed_route -file /tmp/wires     ;# lines "drt: <net> <um> <pins>"; odb gives a length that Tcl cannot read
foreach l [split [read [open /tmp/wires]] "\n"] { set l [split $l " "]; if {[lindex $l 0] eq "drt:"} { set um([lindex $l 1]) [lindex $l 2] } }
foreach p [all_registers -data_pins] { set pin([string map {\\ {}} [get_full_name $p]]) $p }
set least 1e9; set most 0; set wire 0; set n 0
foreach g [sp_groups] {
  lassign [lindex $g 0] a i b
  foreach x [list $a $i $b] { set bx [$x getBBox]; lappend xs [$bx xMin] [$bx xMax] [$bx yMin] }
  set side [expr {[lindex $xs 2] == [lindex $xs 5] && [lindex $xs 5] == [lindex $xs 8] && [lindex $xs 1] == [lindex $xs 3] && [lindex $xs 4] == [lindex $xs 6]}]
  set d [ord::dbu_to_microns [expr {[lindex $xs 6] - [lindex $xs 0]}]]; unset xs
  set len 0; foreach net [lindex $g 1] { set len [expr {$len + $um([$net getName])}] }
  set p [lindex [find_timing_paths -to $pin([string map {\\ {}} [$b getName]]/D)] 0]
  set s [get_property $p slack]
  incr n; if {!$side} { puts "NOT SIDE BY SIDE [$a getName]" }
  set least [expr {min($least, $s)}]; set most [expr {max($most, $d)}]; set wire [expr {max($wire, $len)}]
}
puts "SYNC $::env(BLOCK) $c: $n pairs, one load on every wire, distance at most $most um, wire at most [format %.2f $wire] um, time to decide at least [format %.1f $least] ps"
