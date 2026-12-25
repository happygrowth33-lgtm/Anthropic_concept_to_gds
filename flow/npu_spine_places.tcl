# npu_spine_places.txt -> ::sp_pin(<port>) = height ("top" for the pins at the upper edge), ::sp_ps(<port>) = ps from there to the tick, ::sp_low and
# ::sp_high = edges of npu_mid_core, ::sp_keep = heights of wires that cross the spine
set f [open /proj/flow/npu_spine_places.txt]; set ::sp_keep {}
foreach l [split [read $f] "\n"] {
  lassign $l a b c
  switch -- $a { "" - height {} middle { set ::sp_low $b; set ::sp_high $c } keep { lappend ::sp_keep $b } default { set ::sp_pin($a) $b; set ::sp_ps($a) $c } }
}
close $f
set ::sp_root [expr {$::sp_high + 8}]                    ;# the clock comes in above npu_mid_core
proc sp_y {port} {                                       ;# where the cells of a pin stand: at its height, but not where the wires of the chain fill metal 6
  set y [expr {$::sp_pin($port) eq "top" ? [ord::dbu_to_microns [[[ord::get_db_block] getDieArea] yMax]] - 3 : $::sp_pin($port)}]
  return [expr {$y > $::sp_low - 3 && $y < $::sp_high + 3 ? $::sp_high + 4 : $y}]
}
