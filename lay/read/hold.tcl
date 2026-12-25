# Hold between registers (no ports) of a database with a balanced clock, in a corner: kinds of ways below BELOW ps
set corner $::env(CORNER); set plat /OpenROAD-flow-scripts/flow/platforms/asap7; set l $plat/lib/NLDM/asap7sc7p5t
foreach f [list {*}[glob ${l}_{AO,OA,SIMPLE}_RVT_${corner}_nldm_211120.lib.gz] ${l}_INVBUF_RVT_${corner}_nldm_220122.lib.gz ${l}_SEQ_RVT_${corner}_nldm_220123.lib] { read_liberty $f }
foreach m $::env(MACROS) { read_liberty /macros/$m/views/${m}_$corner.lib }
foreach f [glob /rams/*_$corner.lib] { read_liberty $f }
read_db $::env(DB).odb; read_sdc $::env(DB).sdc; source /flow/long_wires_rc.tcl; estimate_parasitics -placement; set_propagated_clock [all_clocks]
set_false_path -from [all_inputs -no_clocks]; set_false_path -to [all_outputs]
proc kind {p} { set n [get_full_name $p]; regsub -all {\\} $n {} n; regsub {/[A-Za-z]+$} $n {} n; regsub {\$_DFF.*$} $n {} n; regsub -all {\[\d+\]} $n {[]} n; regsub -all {\d+} $n {#} n; return $n }
foreach {what cmp} {max -max min -min} {
  puts "TIME $corner $what worst [format %.1f [worst_slack $cmp]] sum [format %.0f [total_negative_slack $cmp]]"
  array unset cnt; array unset worst; set k 0; array unset by
  foreach p [find_timing_paths -path_delay $what -group_path_count 30000 -endpoint_path_count 1 -slack_max [expr {$what eq "min" ? $::env(BELOW) : 0}]] {
    set s [get_property $p slack]; incr k; incr by([expr {int(floor($s / 20.0)) * 20}])
    set g "[kind [get_property $p startpoint]] -> [kind [get_property $p endpoint]]"
    if {![info exists cnt($g)]} { set cnt($g) 0; set worst($g) 1e9 }; incr cnt($g); if {$s < $worst($g)} { set worst($g) $s }
  }
  puts "TIME $corner $what: $k ends below, by 20 ps: [lmap b [lsort -integer [array names by]] {format %s:%s $b $by($b)}]"
  set rows {}; foreach g [array names cnt] { lappend rows [list $worst($g) $cnt($g) $g] }
  foreach r [lrange [lsort -real -index 0 $rows] 0 [expr {[info exists ::env(ROWS)] ? $::env(ROWS) : 24}]] { puts [format "TIME %8.1f ps %5d  %s" [lindex $r 0] [lindex $r 1] [lindex $r 2]] }
}
if {[info exists ::env(FULL)]} { report_checks -path_delay min -format full_clock_expanded -fields {slew cap net} -digits 1 -group_path_count $::env(FULL) }
exit
