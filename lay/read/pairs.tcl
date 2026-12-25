# Which groups of registers talk to each other, and how much time each way has left when all tick at the same moment. Groups are the branches of the clock plan:
# every macro one, registers by height and column, those behind clock gates (g) apart from the others (p); pins by the side they stand on.
# Written to /out/<OUT>.reg (register, group, place) and /out/<OUT>.max/.min (launching group, catching group, slack, end).
set ::env(NOLAT) 1; source /read/paths_head.tcl
set block [ord::get_db_block]
array set depth {hbf_rd_port 181 hbf_rd_dir 151 hbf_ecc_dec 243}
proc region {x y} {
  foreach {n y0 y1} {bot 0 11 dec 11 248 fil 248 268 mid 925 936 top 1684 1702 por 1702 1901} { if {$y >= $y0 && $y < $y1} { return $n[expr {int(min($x, 430) / 108)}] } }
  foreach {n y1} {a 431 b 597 c 761 d 925 e 1100 f 1266 g 1431 h 1597 i 1684} { if {$y < $y1} { return $n[expr {$x < 54 ? 0 : $x < 162 ? 1 : $x < 270 ? 2 : $x < 378 ? 3 : 4}] } }
}
proc short {n} {                               ;# branch names as in the plan
  regsub -all {\\} $n {} n
  if {[regexp {grp\[(\d)\]\.half\[(\d)\]\.u_buf\.m\.col\[(\d)\]} $n -> g h c]} { return m$g$h$c }
  if {[regexp {grp\[(\d)\]\.u_dir} $n -> g]} { return dir$g }
  if {[regexp {port\[(\d)\]\.u_port} $n -> g]} { return port$g }
  if {[regexp {port\[(\d)\]\.(u_\w+)\.m} $n -> g u]} { return $u$g }
  if {[regexp {cd\[(\d)\]\.dec\[(\d)\]\.u_dec} $n -> a b]} { return dec[expr {2 * $a + $b}] }
  error "no name for $n"
}
set_clock_latency 1100 [get_clocks io]; set_clock_latency 1100 [get_clocks clk]
set f [open /out/$::env(OUT).reg w]
proc note {it group early} {
  set b [$it getBBox]; set i [string map {\\ {}} [[$it getInst] getName]]; set p "$i/[[$it getMTerm] getName]"; set ::of($i) $group
  lappend ::grp($group) $p; set_clock_latency [expr {1100 - $early}] [get_pins $p]
  puts $::f "$i $group [expr {([$b xMin] + [$b xMax]) / 2000.0}] [expr {([$b yMin] + [$b yMax]) / 2000.0}] $early"
}
proc at {it} { set b [$it getBBox]; return [region [expr {([$b xMin] + [$b xMax]) / 2000.0}] [expr {([$b yMin] + [$b yMax]) / 2000.0}]] }
foreach it [[$block findNet clk] getITerms] {
  set i [$it getInst]; set m [[$i getMaster] getName]
  if {[$i isBlock]} { note $it [short [$i getName]] [expr {[info exists depth($m)] ? $depth($m) : 0}]; continue }
  if {![string match ICG* $m]} { note $it p[at $it] 0; continue }
  note $it g[at $it] 60
  foreach j [[[$i getFirstOutput] getNet] getITerms] { if {[$j isInputSignal]} { note $j g[at $j] 0 } }
}
close $f
foreach g [array names grp] { group_path -name $g -from [get_pins $grp($g)] }
proc side {p} {                                ;# pins by side and height
  set b [[$::block findBTerm [string map {\\ {}} $p]] getBBox]; set x [expr {[$b xMin] / 1000.0}]; set y [expr {[$b yMin] / 1000.0}]
  return [expr {$y > 1895 ? "IOtop" : $y < 5 ? "IObot" : $x > 425 ? ($y < 300 ? "IOlow" : $y < 1700 ? "IOcfg" : "IOinv") : "IOleft"}]
}
array set ins {}; foreach p [all_inputs -no_clocks] { set n [get_full_name $p]; set s [side $n]; set of($n) $s; lappend ins($s) $p }
foreach p [all_outputs] { set n [get_full_name $p]; set of($n) [side $n] }
foreach s [array names ins] { group_path -name $s -from $ins($s) }
puts "[array size grp] groups, [array size ins] of pins"
foreach mode {max min} {
  set f [open /out/$::env(OUT).$mode w]; set k 0
  foreach p [find_timing_paths -path_delay $mode -group_path_count 60000 -endpoint_path_count 1 -slack_max [expr {$mode eq "max" ? 500 : 350}]] {
    set a [get_full_name [get_property $p startpoint]]; set b [get_full_name [get_property $p endpoint]]; set r [list]
    foreach n [list $a $b] { set n [string map {\\ {}} $n]; if {![info exists of($n)]} { regsub {/[^/]*$} $n {} n }; lappend r [expr {[info exists of($n)] ? $of($n) : "?"}] }
    puts $f "$r [format %.1f [get_property $p slack]] [string map {\\ {} { } _} $a] [string map {\\ {} { } _} $b]"; incr k
  }
  close $f; puts "$mode: $k ways"
}
exit
