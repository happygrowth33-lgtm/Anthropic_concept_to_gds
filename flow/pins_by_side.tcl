# Pins of a hard macro by side: /proj/flow/pins/<block>.txt has lines "top ar_* r_*", "bottom ...", "left ...", "right ...".
# A pattern is matched against the name of the port without its index. Every port must match exactly one line.
set sides [dict create top {} bottom {} left {} right {}]
set rules {}
set f [open /proj/flow/pins/$::env(BLOCK).txt]
foreach line [split [read $f] "\n"] {
  set w [regexp -all -inline {\S+} [regsub {#.*} $line ""]]
  if {[llength $w] > 1} { lappend rules $w }
}
close $f
set bad {}
foreach bterm [[ord::get_db_block] getBTerms] {
  if {[$bterm getSigType] in {POWER GROUND}} { continue }
  set name [$bterm getName]
  set base [regsub -all {\\?\[.*$} $name ""]
  set hit {}
  foreach r $rules { foreach p [lrange $r 1 end] { if {[string match $p $base]} { lappend hit [lindex $r 0]; break } } }
  if {[llength $hit] != 1} { lappend bad "$name: [llength $hit]" } else { dict lappend sides [lindex $hit 0] $name }
}
if {[llength $bad]} { error "ports without exactly one side: [lrange $bad 0 9] ... [llength $bad] in all" }
dict for {side names} $sides {
  if {[llength $names]} { set_io_pin_constraint -pin_names $names -region $side:*; puts "pins on the $side edge: [llength $names]" }
}
