# Common to the cores of a channel strip (npu). Joints: two blocks that face each other have every wire at the same place, so that straight pieces of
# metal join them and nothing has to be routed between them. Both name the same window with the same list in the same order; "^601" in a list jumps to
# its place 601, for wires that only the block on the other side has. The power stripes of all these cores have the same phase in x.
# (:: because the flow reads these files inside a procedure)
# A strap that stops above a memory or a block before the edge takes its track all the same, since that of the neighbour does not stop there: else the
# two count different free tracks, and every wire behind this place stands beside its partner.
set ::pw_grid 1
set ::joints {}; if {![info exists ::joint_x]} { set ::joint_x 0 }           ;# joint_x: where the frame of the cores begins in this block
proc joint {f side layer a b args} {
  set a [expr {$a + $::joint_x}]; set b [expr {$b + $::joint_x}]
  if {[llength [set own [lsearch -all -inline -not $args ^*]]]} { puts $f "$side $layer $a $b [join $own]" }        ;# for pins_window.tcl, any place in the window
  lappend ::joints [list $side $layer $a $b $args]
}
proc joints_place {} {                                                      ;# after pins_window.tcl, with its procedures and its rule
  foreach j $::joints {
    lassign $j side layer a b list; set names {}
    foreach w $list {
      if {[string index $w 0] ne "^"} { lappend names {*}[pw_ports $w]; continue }
      set to [string range $w 1 end]
      if {[llength $names] > $to} { error "joint: [llength $names] wires before $w" }
      while {[llength $names] < $to} { lappend names "" }
    }
    set free [pw_free $side $layer $a $b]; set n [llength $names]; set m [llength $free]
    if {$m < $n} { error "joint $side $layer $a..$b: $m tracks for $n wires" }
    for {set k 0} {$k < $n} {incr k} {
      if {[set p [lindex $names $k]] ne ""} { pw_put $p $side $layer [expr {$::pw_first($layer) + [lindex $free [expr {int($k * double($m - 1) / ($n - 1))}]] * $::pw_pitch($layer)}] }
    }
  }
}
# The wires along the strip, between two segments of activations or a segment and the core at its end (npu_act_seg_pins.tcl has them all):
# ul: 4 x (valid + 512 bits) on M7; then on M5 xw (4 banks), dl (valid + 2,048 bits), um (136 bits), dm (328 bits)
proc strip_joint {f side ul xw dl um dm_low dm_high} {                      ;# every argument is a list of ports; empty: this block has none of them
  for {set p 0} {$p < 4} {incr p} { joint $f $side M7 [expr {0.6 + 60.6 * $p}] [expr {61.0 + 60.6 * $p}] {*}[lindex $ul $p] ^513 }
  foreach b {0 1 2 3} { set x($b) [expr {$xw eq "" ? "" : [string map [list @ @$b # \[$b\]] $xw]}] }
  joint $f $side M5   5.8 117.3 {*}$x(0) ^88 {*}[lindex $dl 0] ^601 {*}$um ^737 {*}$dm_low ^833 {*}[lindex $dl 1] ^1345 {*}$x(1) ^1433
  joint $f $side M5 125.9 237.5 {*}$x(2) ^88 {*}[lindex $dl 2] ^600 {*}$dm_high ^832 {*}[lindex $dl 3] ^1344 {*}$x(3) ^1432
}
set xw_out {xw_v_o# xw_row_o{4}@ xw_addr_o{4}@ xw_data_o{4}@}
# $tile is the edge of a core that faces the FP4 tile: weights and results stand exactly opposite its pins (npu_tile_x.txt)
proc tile_windows {f tile} {
  puts $f "$tile M5 238.2 244.6 sg_valid_o sg_ready_i sg_o w_valid w_ready y_valid y_side cfg_s32 seg_groups x_gnt t_rst_n"
  puts $f "$tile M5 259.7 641.4 w_data y_data"
}
proc tile_pins {tile} {
  set f [open /proj/flow/npu_tile_x.txt]
  foreach line [split [read $f] "\n"] { if {[scan $line "%s %d %f" n i x] == 3} { pw_put "$n\[$i\]" $tile M5 $x } }
  close $f
}
# the middle: what both edges have, in the order of npu_mid_core
set mid_common {sg_valid_i sg_ready_o sg_i s32_i y_room r_valid r_ready r_side xw_v_i xw_row_i xw_addr_i xw_data_i}
