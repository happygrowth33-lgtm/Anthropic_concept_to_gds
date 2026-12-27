# Only the d19 layout. The two buffer groups for ring[4:11] overlap by one
# bank in each direction. Give each buffer its four adjacent memories.
# The address clock for ports 2/3 also takes a long detour. Route these three
# nets again with M6/M7 guides. The detailed router may adjust nearby wires.
proc repair_link_clock {block} {
  set cut {}
  foreach {leaf banks} {1 {4 5 6 8} 2 {7 9 10 11} 9 {2 3}} {
    set name clknet_leaf_${leaf}_clk
    set net [$block findNet $name]
    if {$net eq "NULL" || [$net getSigType] ne "CLOCK"} { error "Missing clock $name" }
    set out [$net getFirstOutput]
    if {$out eq "NULL" || [[$out getInst] getName] ne "clkbuf_leaf_${leaf}_clk"} { error "Unexpected driver of $name" }
    set loads {}
    foreach t [$net getITerms] {
      if {[$t isOutputSignal]} { continue }
      set inst [string map {\\ {}} [[$t getInst] getName]]
      if {[[$t getMTerm] getName] ne "clk"} { error "Unexpected pin on $name" }
      if {$leaf == 9} {
        if {![regexp {^u_rx\.u_q\.port\[([0-9]+)\]\.u_aw\.u_ram\.m\.col\[0\]\.u_ram$} $inst -> i]} { error "Unexpected load $inst" }
      } else {
        if {![regexp {^u_rx\.u_q\.ring\[([0-9]+)\]\.u_fifo\.u_ram\.m\.col\[0\]\.u_ram$} $inst -> i]} { error "Unexpected load $inst" }
        set pin($i) $t
      }
      lappend loads $i
    }
    if {[lsort -integer $loads] ne $banks || [llength [$net getBTerms]]} { error "Unexpected loads on $name" }
    lappend cut $name
  }
  # Stop if either path contains a gate or an inverter before they meet.
  foreach i {7 8} {
    set net [$pin($i) getNet]
    set leafnet($i) $net
    set path($i) {}
    while {[$net getFirstOutput] ne "NULL"} {
      set driver [[$net getFirstOutput] getInst]
      if {![string match BUFx* [[$driver getMaster] getName]]} { break }
      set net [[$driver findITerm A] getNet]
      if {[$net getName] in $path($i)} { error "Clock loop" }
      lappend path($i) [$net getName]
    }
  }
  if {![llength $path(7)] || [lindex $path(7) end] ne [lindex $path(8) end]} { error "FIFO clocks do not share a buffered source" }
  foreach {i j} {7 8 8 7} {
    $pin($i) disconnect
    $pin($i) connect $leafnet($j)
    puts "ECO ring $i clock -> [$leafnet($j) getName]"
  }
  return $cut
}
