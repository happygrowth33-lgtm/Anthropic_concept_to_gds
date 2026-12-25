# When the branches of the clock plan tick in another corner: database, constraints and list of branches of plan_try.tcl (OUT) or of a run (LIST)
set corner $::env(CORNER); set plat /OpenROAD-flow-scripts/flow/platforms/asap7; set l $plat/lib/NLDM/asap7sc7p5t
foreach f [list {*}[glob ${l}_{AO,OA,SIMPLE}_RVT_${corner}_nldm_211120.lib.gz] ${l}_INVBUF_RVT_${corner}_nldm_220122.lib.gz ${l}_SEQ_RVT_${corner}_nldm_220123.lib] { read_liberty $f }
foreach m $::env(MACROS) { set lib /macros/$m/views/${m}_$corner.lib; read_liberty $lib
}
set f [open /out/depths.txt]; while {[gets $f x] >= 0} { if {[lindex $x 0] eq $corner} { set ::cp_tree([lindex $x 1]) [lindex $x 2] } }; close $f
foreach f [glob /rams/*_$corner.lib] { read_liberty $f }
read_db /out/$::env(OUT).odb; read_sdc /out/$::env(OUT).sdc; source /flow/long_wires_rc.tcl; estimate_parasitics -placement
set f [open /flow/clock_plan.tcl]; set x [read $f]; close $f; set x [string range $x 0 [string first "\nif {!\[info exists ::cp_built\]}" $x]]; set ::cp_branches {}; eval $x
array set ::cp_tree {ram2p_2048x129 0 ram2p_4096x27 0 ram2p_512x32m 0}
rename cp_iterm cp_iterm_any; proc cp_iterm {what} { if {![info exists ::cp_found($what)]} { set ::cp_found($what) [cp_iterm_any $what] }; return $::cp_found($what) }
set f [open /out/$::env(OUT).txt]; while {[gets $f b] >= 0} { lappend ::cp_branches $b }; close $f
set_propagated_clock [all_clocks]; cp_arrivals; set r {}
foreach b $::cp_branches { lassign [cp_time $b] m lo hi; lappend r [list [lindex $b 1] $m $lo $hi] }
set r [lsort -real -index 1 $r]
puts [format "CORNER %s branches %.0f .. %.0f, all registers %.0f .. %.0f" $corner [lindex $r 0 1] [lindex $r end 1] [lindex [lsort -real -index 2 $r] 0 2] [lindex [lsort -real -index 3 $r] end 3]]
puts "CORNER $corner first [lmap x [lrange $r 0 9] {format %s:%.0f [lindex $x 0] [lindex $x 1]}]"; puts "CORNER $corner last [lmap x [lrange $r end-9 end] {format %s:%.0f [lindex $x 0] [lindex $x 1]}]"
exit
