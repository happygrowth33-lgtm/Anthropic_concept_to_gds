# Power as in sign-off and voltage drop. Busy: new random data on every bus each cycle. Idle: only the clock moves. Glitches are not included.
proc busy {} {
  set_power_activity -input -activity 0.5 -duty 0.5
  foreach {p a d} {rst_n 0 1 cfg_burst 0 1 lane_id 0 0 int4_i 0 1 tok_i 0 0.5 v_i 0 1 first_i 0.03 0.016 last_i 0.03 0.016
                   cmd_valid 0 0 r_valid 0.375 0.75 w_ready 0.375 0.75 ar_ready 0 1} {
    if { [llength [get_ports -quiet $p*]] } { set_power_activity -input_ports [get_ports $p*] -activity $a -duty $d }
  }
}
proc idle {} {
  set_power_activity -input -activity 0 -duty 0
  foreach {p d} {rst_n 1 v_i 0 r_valid 0 cmd_valid 0 w_ready 0} {
    if { [llength [get_ports -quiet $p]] } { set_power_activity -input_ports [get_ports $p] -activity 0 -duty $d }
  }
}
# mW of everything the tool counts: our own cells and the memories, whose models have an energy. Our hard macros count nothing there.
proc power_mw {} { with_output_to_variable t { report_power -digits 6 }; regexp -line {^Total\s+\S+\s+\S+\s+\S+\s+(\S+)} $t -> w; return [expr {1e3 * $w}] }
# What one of our hard macros takes, busy or idle, with everything inside it: from its own sign-off, mounted at /macros
proc macro_mw {name corner how} {
  if {[catch { open /macros/$name/signoff_$corner.txt } f]} { return "" }
  set t [read $f]; close $f
  set here 0; set w ""
  foreach line [split $t \n] {
    if {[lindex $line 0] eq "SIGNOFF" && [lindex $line 4] eq "power_${how}_mw"} { return [lindex $line 5] }
    if {[lindex $line 0] eq "POWER"} { set here [expr {[lindex $line 1] eq $how}] }
    if {$here && [lindex $line 0] eq "Total"} { set w [expr {1e3 * [lindex $line 4]}] }                          ;# a run from before that line
  }
  return $w
}
# our hard macros of the open block: instance and kind. Memories (from RAMS) have a power of their own in the model
proc hard_macros {} {
  set o {}
  foreach i [[ord::get_db_block] getInsts] { set m [[$i getMaster] getName]; if {[[$i getMaster] isBlock] && ![string match ram2p_* $m]} { lappend o [$i getName] $m } }
  return $o
}
