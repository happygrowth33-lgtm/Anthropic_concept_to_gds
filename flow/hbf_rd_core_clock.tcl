# Clock of hbf_rd_core for clock_plan.tcl. The tree of clock_tree_synthesis went round the memories (its buffers may only stand in channels of 4 um): one
# half of the core ticked 300 ps after the other. Here: from the pin along the middle band to the channel between the memory columns 2 and 3, there a line up and
# a line down; at the height of every row of memories branches to its four memories and to the registers in the channels, at the ends to the bands and macros.
# Steps: 97 um on the lines (the lower one ends with a repeater at its end), 108 on the branches (the pitch of the channels, so that every repeater stands in one). Nine taps hang on a line at every row
# of memories: small buffers, else each hop costs 87 ps for 120 um and the decoders tick after 1,140 ps.
proc cp_tap {name line y pts end} {
  set x [expr {[lindex $::cp_seg($line) 0 0] - 6}]
  set n [cp_buf $::cp_mid [cp_buf [expr {$line eq "foot" ? $::cp_mid : "BUFx5_ASAP7_75t_R"}] [cp_net_at $line $y] [expr {$x + 3}] $y cp_t_$name] $x $y cp_u_$name]
  return [lindex [cp_walk $n [list [list $x $y] {*}$pts $end]] end 2]
}
set ::cp_big BUFx16f_ASAP7_75t_R
set ::cp_step 120; cp_line trunk clk {424 931} {322 931}
set ::cp_step 96.7
cp_line up    trunk@931 {322 933} {322 1692}
cp_line down  trunk@931 {322 929} {322 252}
cp_line foot  down@252  {322 8} {322 7}                  ;# 240 um without a repeater: no rows between the decoders
set ::cp_step 108
foreach {g h y} {0 0 1431.6 0 1 1266.2 1 0 1100.7 1 1 935.3 2 0 762.4 2 1 597.0 3 0 431.5 3 1 266.1} {
  foreach c {0 1 2 3} { cp_macro m$g$h$c "grp\\\[$g\\\].half\\\[$h\\\].u_buf.m.col\\\[$c\\\].u_ram/clk" [expr {$y > 931 ? {up} : {down}}] $y }
}
foreach p {0 1 2 3} x {53.8 161.3 268.9 376.5} {
  cp_macro dir$p  "grp\\\[$p\\\].u_dir/clk"    up 1690 [list $x 1692]
  cp_macro port$p "port\\\[$p\\\].u_port/clk"  up 1690 [list $x 1692]
  cp_macro dec$p  "cd\\\[[expr {$p / 2}]\\\].dec\\\[[expr {$p % 2}]\\\].u_dec/clk" foot 8 [list $x 8]
  # the small memories of a port: up through the gap beside it
  foreach m {u_list u_id_ar u_id_r} yy {1792.3 1792.3 1836.8} { cp_macro $m$p "port\\\[$p\\\].$m.m.col\\\[0\\\].u_ram/clk" up 1690 [list $x 1692] [list $x 1790] }
}
# registers: bands in four pieces, channels by column and height; clock gates apart from the registers that hang on the tree itself, since those behind a gate
# tick 70 to 220 ps after its clock pin
set all $::cp_flat; set gates {}; set plain {}
foreach f $all { if {[string match ICG* [[[[lindex $f 0] getInst] getMaster] getName]]} { lappend gates $f } else { lappend plain $f } }
# the early note from the decoders to the directories stands half way up and wants its clock 900 ps after the pin, as late as the decoders send it. So its clock
# comes the way of the data, from a tap near the lower end up again, and not through 600 ps of delay cells in the middle.
set note {}; set rest {}
foreach f $plain { if {[string match note_early.* [[[lindex $f 0] getInst] getName]]} { lappend note $f } else { lappend rest $f } }
set ::cp_flat $note; cp_region pnote 0 0 431 1901 down 350 {320 352} {320 858}; set plain $rest
foreach k {g p} list [list $gates $plain] {
  set ::cp_flat $list
  foreach {n y0 y1 line y} {bot 0 11 foot 8  dec 11 248 foot 8  fil 248 268 down 257  mid 925 936 up 934  top 1684 1702 up 1690  por 1702 1901 up 1690} {
    foreach c {0 1 2 3} x0 {0 108 216 324} x1 {108 216 324 431} { cp_region $k$n$c $x0 $y0 $x1 $y1 $line $y [list [expr {($x0 + $x1) / 2}] $y] }
  }
  foreach {n y0 y1 line y} {a 268 431 down 350  b 431 597 down 514  c 597 761 down 680  d 761 925 down 843  e 936 1100 up 1018  f 1100 1266 up 1183  g 1266 1431 up 1348  h 1431 1597 up 1514  i 1597 1684 up 1640} {
    foreach c {0 1 2 3 4} x0 {0 54 162 270 378} x1 {54 162 270 378 431} { cp_region $k$n$c $x0 $y0 $x1 $y1 $line $y }
  }
  if {[llength $::cp_flat]} { error "clock plan: [llength $::cp_flat] ends in no region" }
}
