# when the clock arrives at registers and memories after its pin, ps
foreach {what ps} [list registers [all_registers -clock_pins] memories [get_pins -quiet -hierarchical */clk*]] {
  array unset at; foreach p $ps { set r [string match *ram* [get_full_name $p]]; if {($what eq "memories") != $r} { continue }; set v [get_property $p arrival_max_rise]; if {$v ne "" && $v ne "NA"} { lappend at(v) $v } }
  if {[info exists at(v)]} { set l [lsort -real $at(v)]; set n [llength $l]; puts [format "%s %d: first %.0f, middle %.0f, 95 %% %.0f, last %.0f" $what $n [lindex $l 0] [lindex $l [expr {$n / 2}]] [lindex $l [expr {$n * 95 / 100}]] [lindex $l end]] }
}
