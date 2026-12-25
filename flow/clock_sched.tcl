# When shall each branch of a planned clock (clock_plan.tcl) tick? Not all at the same moment: as early as the ways between them allow. The farthest branch
# of a core of 1.9 mm ticks 800 ps after the nearest one; to make all equally late took 60 ns of delay cells in hbf_rd_core, the ways themselves need 8 ns.
#   cs_ends                       the registers and macros behind every branch: list {branch pin} ..., and {branch pin gate} for clock gates: ways end at their enables
#   cs_run <corners>              measures all ways between branches with the tree as it stands, in a second process per corner (clock_sched_ways.tcl, the limit
#                                 of memory has to allow for two), and computes the smallest delays (clock_sched.py); returns {branch ps} ...
#   cs_given <file>               the delays of an earlier run instead (the first round of a tree that is built again on the same places)
#   cs_apply {{branch ps} ...}    delay cells at the taps, slow ones (cp_slow, CS_SLOW ps each) and fine ones (cp_fine, CS_FINE ps)
# CS_PINS: clock of the neighbours at the pins, ps after the clock pin. Further settings: head of clock_sched.py.
if {![llength [info commands cp_iterm_any]]} {           ;# looked up 200 times in 110,000 cells
  rename cp_iterm cp_iterm_any
  proc cp_iterm {what} { if {![info exists ::cp_found($what)]} { set ::cp_found($what) [cp_iterm_any $what] }; return $::cp_found($what) }
}
proc cs_ends {} {
  array set clocked {}; foreach p [all_registers -clock_pins] { set clocked([string map {\\ {}} [get_full_name $p]]) 1 }
  set out {}
  foreach b $::cp_branches {
    if {[lindex $b 0] ne "region"} { lappend out [list [lindex $b 1] [string map {\\ {}} [set i [cp_iterm [lindex $b 2]]; string cat [[$i getInst] getName] / [[$i getMTerm] getName]]]]; continue }
    set todo [list [$::cp_block findNet [lindex $b 2]]]
    while {[llength $todo]} {
      set todo [lassign $todo net]
      foreach it [$net getITerms] {
        if {![$it isInputSignal]} { continue }
        set i [$it getInst]; set n [string map {\\ {}} "[$i getName]/[[$it getMTerm] getName]"]; if {[info exists clocked($n)]} { lappend out [list [lindex $b 1] $n] }
        if {[string match ICG* [[$i getMaster] getName]]} { lappend out [list [lindex $b 1] $n gate] }
        if {![string match DFF* [[$i getMaster] getName]] && ![$i isBlock]} { set o [$i getFirstOutput]; if {$o ne "NULL" && [$o getNet] ne "NULL"} { lappend todo [$o getNet] } }
      }
    }
  }
  return $out
}
proc cs_measure {corners} {              ;# -> folder with ways_<corner>.max and .min
  set d [file normalize $::env(OBJECTS_DIR)/sched]; file mkdir $d; foreach f [glob -nocomplain $d/ways_* $d/times_*] { file delete $f }
  global_connect; write_db $d/now.odb; write_sdc -no_timestamp $d/now.sdc
  set f [open $d/branches.txt w]; foreach e [cs_ends] { puts $f $e }; close $f
  set ::env(DIR) $d; set ::env(CLOCK) [get_name [lindex [get_clocks $::env(CLOCK_PORT)] 0]]
  if {[info exists ::env(LAYER_PARASITICS_FILE)]} { set ::env(WIRES) $::env(LAYER_PARASITICS_FILE) }
  foreach c $corners { set ::env(CORNER) $c; catch { exec [info nameofexecutable] -exit -no_init -no_splash [file dirname $::env(CLOCK_PLAN)]/clock_sched_ways.tcl 2>@1 } log; foreach l [split $log "\n"] { if {[regexp {^clock_sched|ERROR|^Error} $l]} { puts $l } } }
  file delete $d/now.odb; return $d
}
proc cs_run {corners} {
  set d [cs_measure $corners]
  puts [exec /opt/orfs-python/bin/python3 [file dirname $::env(CLOCK_PLAN)]/clock_sched.py $d 2>@1]
  set f [open $d/delays.txt]; set out [split [string trim [read $f]] "\n"]; close $f; return $out
}
proc cs_given {file} { set f [open $file]; set out [split [string trim [read $f]] "\n"]; close $f; return $out }
proc cs_apply {delays} {
  set slow [expr {[info exists ::env(CS_SLOW)] ? $::env(CS_SLOW) : 61.0}]; set fine [expr {[info exists ::env(CS_FINE)] ? $::env(CS_FINE) : 16.0}]; set ns 0; set nf 0
  foreach e $delays {
    lassign $e b ps; set k [expr {int($ps / $slow + 0.2)}]; set j [expr {int(max(0.0, $ps - $k * $slow) / $fine + 0.4)}]
    if {$k > 0} { cp_delay $b $::cp_slow $k; incr ns $k }; if {$j > 0} { cp_delay $b $::cp_fine $j; incr nf $j }
  }
  global_connect; puts "clock_sched: $ns slow and $nf fine delay cells for [llength $delays] branches"
}
