# Clock in the centre of the lower edge. The four SRAMs span x=7.344..151.200
# and leave two vertical channels. Keep a branch in each channel so no
# register has to take its clock from the other side of a memory.
set ::cp_tree(ram2p_4096x128) 0
set ::cp_step 96
set ::cp_big BUFx16f_ASAP7_75t_R
cp_line root clk {79.5 4.0} {79.5 5.0}
cp_line west root@4 {5.4 4.0} {5.4 1017.0}
cp_line east root@4 {156.6 4.0} {156.6 1017.0}
# Keep the two buffers of each tap close to their line. The next buffer
# or clock pin is within one repeater interval.
proc cp_tap {name line y pts end} {
  set x [expr {$line eq "west" ? 5.2 : 156.8}]
  set first [cp_buf $::cp_mid [cp_net_at $line $y] $x $y cp_t_$name]
  return [cp_buf $::cp_mid $first [expr {$x - 1.8}] $y cp_u_$name]
}
foreach {i y} {0 9.036 1 243.180 2 547.308 3 782.316} {
  cp_macro sram$i "u_buf.m.col?$i?.u_ram/clk" west $y
}
# The lower and upper margins and the 72.576 um band in the middle
# have space for cells across the full width. Give them their own taps.
foreach {side x0 x1} {west 0 79.5 east 79.5 159} {
  set i 0
  set y0 0
  foreach y1 {10 126 241 358 474 511 547 664 781 898 1013 1022} {
    cp_region $side[incr i] $x0 $y0 $x1 $y1 $side [expr {($y0 + $y1) * 0.5}]
    set y0 $y1
  }
}
