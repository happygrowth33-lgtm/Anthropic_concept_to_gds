# Weights enter and results leave at the top, above their lane; activations and their addresses
# on the left beside their row; everything else on the left of the control strip.
source /proj/flow/pins.tcl
for {set p 0} {$p < 4} {incr p} {
  set x0 [expr {8.64 + 5.184 + $p * 97.2}]
  set k 0
  foreach x [tracks [expr {$x0 + 1}] [expr {$x0 + 91}] 976] {
    # 512 weight and 464 result pins in turn, as far as both last
    set i [expr {$k / 2}]
    if {$k < 928} { set name [expr {$k % 2 ? "y_data\[[expr {$p * 464 + $i}]\]" : "w_data\[[expr {$p * 512 + $i}]\]"}]
    } else { set name "w_data\[[expr {$p * 512 + 464 + $k - 928}]\]" }
    put $name M5 $x $::top; incr k
  }
}
# heights of the address pins above the lower edge of their group, all free between those of x_rdata
set f [open /proj/flow/npu_tile_addr_y.txt]
foreach line [split [read $f] "\n"] {
  if {[string match "#*" $line] || [llength $line] != 3} continue
  lassign $line row k y; set addr_y($row,$k) $y
}
close $f
set rest {}
foreach bterm [$::block getBTerms] {
  set name [$bterm getName]
  if {[$bterm getSigType] in {POWER GROUND} || $name eq "clk" || [regexp {^(w|y)_data} $name]} continue
  if {[regexp {^x_rdata} $name]} {
    put $name M4 0 [lindex [opposite $bterm] 1]
  } elseif {[regexp {^x_(re|raddr)\[(\d+)\]} $name -> kind i]} {
    # M4, straight across to the pins of npu_act_seg: the step of the groups is a multiple of its pitch, not of that of M6
    if {$kind eq "re"} { set t $i; set k 0 } else { set t [expr {$i / 12}]; set k [expr {1 + $i % 12}] }
    put $name M4 0 [expr {3.024 + (3 - $t / 8) * 744.336 + $addr_y([expr {$t % 8}],$k)}]
  } else { lappend rest $name }
}
# the clock enters at half height, in the gap between groups 1 and 2: from the top the way down to the last group is twice as long
put clk M4 0 [expr {0.012 + 0.048 * 31062}]
set k 0
foreach name [lsort -dictionary $rest] { put $name M4 0 [expr {0.012 + 0.048 * round(($::top - 28 + $k * 25.0 / [llength $rest]) / 0.048)}]; incr k }
puts "[llength $rest] control pins on the left of the control strip"
