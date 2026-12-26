# Power as in sign-off and voltage drop. Busy: new random data on every bus each cycle. Idle: only the clock moves. Glitches are not included.
# The tool divides an activity by the shortest period of all clocks, and a clock made from another one (clk_o of hbf_die_pins) has period 0 until it is settled
proc busy {} {
  sta::update_generated_clks
  set_power_activity -input -activity 0.5 -duty 0.5
  foreach {p a d} {rst_n 0 1 cfg_burst 0 1 lane_id 0 0 int4_i 0 1 tok_i 0 0.5 v_i 0 1 first_i 0.03 0.016 last_i 0.03 0.016
                   cmd_valid 0 0 r_valid 0.375 0.75 w_ready 0.375 0.75 ar_ready 0 1} {
    if { [llength [get_ports -quiet $p*]] } { set_power_activity -input_ports [get_ports $p*] -activity $a -duty $d }
  }
}
proc idle {} {
  sta::update_generated_clks
  set_power_activity -input -activity 0 -duty 0
  foreach {p d} {rst_n 1 v_i 0 r_valid 0 cmd_valid 0 w_ready 0} {
    if { [llength [get_ports -quiet $p]] } { set_power_activity -input_ports [get_ports $p] -activity 0 -duty $d }
  }
}
# The wires of a finished ASAP7 layout, as the layout step has extracted them. The archives in the branch layout-databases do not hold that file:
# then they are extracted here once more, with the same rules, so that sign-off and voltage drop can be repeated from an archive.
proc wires {base} {
  if {[file exists $base.spef]} { read_spef $base.spef; return }
  define_process_corner -ext_model_index 0 X; set_extraction_rules_file /OpenROAD-flow-scripts/flow/platforms/asap7/rcx_patterns.rules; extract_parasitics
  set f /work/wires_[pid].spef; write_spef $f; read_spef $f; file delete $f {*}[glob -nocomplain *.totCap]
  puts "wires extracted again from [file tail $base].odb: no [file tail $base].spef beside it"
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

# Memories. Their models booked the energy of an access at every clock, used or not, until 25 December, 21:15 UTC (found by the owner of hbf_blk). ram_macro.py writes
# it with the condition now: one access for re, one for we, 3 % of one (assumed) at rest. Folders from before are read as if they had it; times are the same.
proc read_ram {f} {
  set h [open $f]; set t [read $h]; close $h
  if {[regexp {internal_power\(\) \{ rise_power\(scalar\) \{ values\("([\d.]+)"\); \} fall_power\(scalar\) \{ values\("[\d.]+"\); \} \}} $t old e]} {
    set new ""
    foreach {when n} {"re & we" 2 "re & !we" 1 "!re & we" 1 "!re & !we" 0.03} {
      set x [format %.4f [expr {$e * $n}]]; append new "internal_power() { when : \"$when\"; rise_power(scalar) { values(\"$x\"); } fall_power(scalar) { values(\"$x\"); } }\n"
    }
    set f /tmp/[file tail $f]; set h [open $f w]; puts $h [string map [list $old $new] $t]; close $h
  }
  read_liberty $f
}
# Every memory reads at every clock (on) or as often as the logic in front of it asks for it (off)
proc memories {how} {
  set re {}; set we {}
  foreach i [[ord::get_db_block] getInsts] { if {[string match ram2p_* [[$i getMaster] getName]]} { lappend re [get_pins [$i getName]/re]; lappend we [get_pins [$i getName]/we] } }
  if {![llength $re]} { return 0 }
  if {$how eq "on"} { set_power_activity -pins $re -activity 0 -duty 1; set_power_activity -pins $we -activity 0 -duty 0 } else { unset_power_activity -pins [concat $re $we] }
  return [llength $re]
}
