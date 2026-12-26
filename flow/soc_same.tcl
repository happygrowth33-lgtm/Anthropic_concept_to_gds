# The slices of a wide word are one circuit, but the front end writes a module for every instance. Modules with the same text become one here, so that
# each kind is synthesised once: a plane of a node with 2,116 bits consists of 233 modules of 19 kinds. Set in <block>.mk:
#   export SYNTH_CANONICALIZE_TCL = /proj/flow/soc_same.tcl
proc soc_plain {text} {                       ;# without line numbers, and with the numbers of the tool counted from 1
  set n 0
  set out {}
  foreach line [split $text \n] {
    if {[string match "*attribute \\\\src *" $line] || [string match "module *" $line]} { continue }
    set words {}
    foreach w [split $line " "] {
      if {[regexp {^\$.*\$\d+} $w]} {
        if {![info exists seen($w)]} { set seen($w) "\$[incr n]" }
        set w $seen($w)
      }
      lappend words $w
    }
    lappend out [join $words " "]
  }
  return [join $out \n]
}
set soc_file $::env(OBJECTS_DIR)/soc_same.rtlil
write_rtlil $soc_file
set f [open $soc_file]; set soc_lines [split [read $f] \n]; close $f
set order {}; set part {}
foreach line $soc_lines {
  lappend part $line
  if {[regexp {^module (\S+)} $line -> name]} { lappend order $name }
  if {$line eq "end"} { set body($name) [join $part \n]; set part {} }
}
set tail [join $part \n]
set before [llength $order]
set again 1
while {$again} {
  set again 0
  set map {}
  array unset kind
  foreach m $order {
    if {![info exists body($m)] || [regexp {attribute \\(blackbox|liberty_cell|top) } $body($m)]} { continue }
    set key [soc_plain $body($m)]
    if {[info exists kind($key)]} { lappend map "  cell $m " "  cell $kind($key) "; unset body($m); set again 1 } else { set kind($key) $m }
  }
  if {$again} { foreach m [array names body] { set body($m) [string map $map $body($m)] } }
}
set f [open $soc_file w]
foreach m $order { if {[info exists body($m)]} { puts $f $body($m) } }
puts $f $tail
close $f
puts "soc_same: [expr {$before - [array size body]}] modules were copies of others, [array size kind] kinds are left"
design -reset
read_rtlil $soc_file
file delete $soc_file
hierarchy -check -top $::env(DESIGN_NAME)
