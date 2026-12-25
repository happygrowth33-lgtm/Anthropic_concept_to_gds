# Every signal pin stands opposite the macro pin it leads to; clock and reset come from the left.
source /proj/flow/pins.tcl
drop_port_buffers
foreach bterm [$::block getBTerms] {
  set name [$bterm getName]
  switch -regexp -- $name {
    {^(w|sw|tok|v|first|last)_i} - {^y(_v)?(\[|$)} { put $name M5 [lindex [opposite $bterm] 0] $::top }
    {^(w|sw|tok|v|first|last)_o} - {^yv?_i} { put $name M5 [lindex [opposite $bterm] 0] 0 }
    {^s?x_i} { put $name M4 0 [lindex [opposite $bterm] 1] }
  }
}
put clk   M6 0 [expr {0.016 + 0.064 * round($::top / 2 / 0.064)}]
put rst_n M6 0 [expr {0.016 + 0.064 * round(($::top / 2 - 2) / 0.064)}]
