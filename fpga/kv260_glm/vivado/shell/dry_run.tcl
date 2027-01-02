# Plays build.tcl without Vivado: tclsh dry_run.tcl. Finds mistakes of Tcl itself, pins of our top that do not exist, and cells that are used
# before they are made, and settings of the processor side (width of both ports, clock) that differ between build.tcl and the overlay
# board/xs-shell.dts. It says NOTHING about whether Vivado accepts the commands or their arguments.
set here [file dirname [file normalize [info script]]]
set out [file join [expr {[info exists env(TMPDIR)] ? $env(TMPDIR) : "/tmp"}] xs_dry_[pid]]
set f [open [file join $here .. .. rtl shell xs_copy_top.v]]; set top [read $f]; close $f
set cells {}; set used {}; set bad {}
set own {create_bd_cell get_bd_pins get_bd_intf_pins}
proc create_bd_cell args {lappend ::cells [lindex $args end]; lappend ::used create_bd_cell; return [lindex $args end]}
proc pin {p} {
    lassign [split $p /] c n
    if {$c ni $::cells} {lappend ::bad "pin $p: no cell $c yet"}
    if {$c eq "top" && ![regexp "\\m(input|output)\\s+wire\\s+(\\\[\[^\\\]\]*\\\]\\s*)?${n}(_awvalid)?\\M" $::top]} {lappend ::bad "xs_copy_top has no $n"}
    return $p
}
proc get_bd_pins p {lappend ::used get_bd_pins; pin $p}
proc get_bd_intf_pins p {lappend ::used get_bd_intf_pins; pin $p}
proc get_property args {switch -glob -- [lindex $args 0] {SLACK {return 1.0} *ACT_FREQMHZ {return 49.999} default {return x}}}
proc get_cells args {return {}}
proc get_nets args {return {}}
proc write_bitstream args {close [open [lindex $args end] w]}
rename exec real_exec
proc exec args {if {[lindex $args 0] ne "bootgen"} {error "exec $args"}; close [open $::bit.bin w]}
rename unknown real_unknown
proc unknown args {lappend ::used [lindex $args 0]; return [lindex $args end]}
set argv [list $out]; set argc 1
set rc [catch {source [file join $here build.tcl]} msg]
file delete -force $out
if {$rc} {lappend bad "build.tcl stops: $msg"}
set f [open [file join $here build.tcl]]; set b [read $f]; close $f
set f [open [file join $here .. .. board xs-shell.dts]]; set d [read $f]; close $f
foreach {what setting codes reg shift} {HPM0 MAXIGP0 {32 0 64 1 128 2} 14 8  "HP0 reads" SAXIGP2 {32 2 64 1 128 0} 4 0  "HP0 writes" SAXIGP2 {32 2 64 1 128 0} 5 0} {
    if {![regexp "\n\\s*CONFIG.PSU__${setting}__DATA_WIDTH (\\d+)" $b - w]} {lappend bad "$what: build.tcl sets no width"; continue}
    if {![regexp "config-afi = \[^;\]*<$reg (\\w+)>" $d - v]} {lappend bad "$what: the overlay does not set register $reg"; continue}
    if {(($v >> $shift) & 3) != [dict get $codes $w]} {lappend bad "$what: build.tcl has $w bits, the overlay writes $v into register $reg"}
}
if {![regexp {assigned-clock-rates = <(\d+)>} $d - hz] || $hz != $mhz * 1000000} {lappend bad "the overlay sets another clock than $mhz MHz"}
puts "commands of Vivado in build.tcl: [lsort -unique [concat $used {get_property get_cells get_nets write_bitstream}]]"
foreach b $bad {puts $b}
puts [expr {$bad eq "" ? "PASS" : "FAIL"}]\ dry_run
exit [expr {$bad ne ""}]
