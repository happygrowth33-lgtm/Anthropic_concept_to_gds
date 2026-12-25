# The part of way_plan.tcl behind the global placement on a placed database, without the registers: does it run, how long are the pieces afterwards
read_db /in/results/asap7/hbf_base_die_ch/base/3_3_place_gp.odb
set f [open /flow/way_plan.tcl]; set text [read $f]; close $f; set at [string first "# ---------------------------------------------------------------- the two calls" $text]
eval [string range $text 0 $at-1]
set ::wp_n 100000; set ::wp_skipped {}; set ::wp_gaps {}; set ::wp_planned 1; set ::wp_fixed {}
proc wp_near {args} {}; proc wp_regs {args} {}
source /flow/hbf_base_die_ch_ways.tcl
eval [string range $text $at end]
# longest pieces between fixed pins now, by base name of the port
set block $::wp_block; array unset v
foreach net [$block getNets] {
  if {[$net getSigType] in {POWER GROUND CLOCK}} { continue }
  set d [$net getFirstOutput]; set all {}
  foreach t [concat [$net getITerms] [$net getBTerms]] { lappend all [wp_xy $t] }
  if {[llength $all] < 2} { continue }
  set xs [lsort -real [lmap p $all {lindex $p 0}]]; set ys [lsort -real [lmap p $all {lindex $p 1}]]
  if {[lindex $ys end] > 131} { continue }
  set l [expr {[lindex $xs end] - [lindex $xs 0] + [lindex $ys end] - [lindex $ys 0]}]
  set r [expr {int($l / 20) * 20}]; incr v($r)
}
foreach r [lsort -integer [array names v]] { puts "pieces of $r .. [expr {$r + 20}] um in the bottom zone: $v($r)" }
# the gap
foreach i [$block getInsts] { if {[[$i getMaster] getName] eq "BUFx4f_ASAP7_75t_R"} { set b [$i getBBox]; if {[$b xMin] > 431000 && [$b xMax] < 433000} { puts "in the gap: [$i getName] [expr {[$b xMin]/1000.0}] [expr {[$b yMin]/1000.0}]" } } }
# names at the ports: every port on a net of its own name, no other net with the name of a port
set bad 0; foreach b [$block getBTerms] { set n [[$b getNet] getName]; if {[string map {\\ {}} $n] ne [string map {\\ {}} [$b getName]]} { if {[incr bad] < 6} { puts "port [$b getName] on net $n" } } }
puts "$bad ports on nets with other names"
write_verilog /out/way_try.v
exit
