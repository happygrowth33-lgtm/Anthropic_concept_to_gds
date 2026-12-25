# After the power grid and its repair (pdn_post.tcl): the pins of the block at their exact places. Hard macros whose pins only have a side
# (IO_CONSTRAINTS = pins_by_side.tcl) leave the places to the pin placer.
if {![info exists ::env(IO_CONSTRAINTS)] || [string trim $::env(IO_CONSTRAINTS)] eq ""} {
  set f /proj/flow/$::env(DESIGN_NAME)_pins.tcl
  source [expr {[file exists $f] ? $f : "/proj/flow/pins_window.tcl"}]
}
