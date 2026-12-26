# Top: the PHY, straight above the pins of the adapter. Bottom: the uppermost segment of activations, which has these wires at the same places as every
# joint of the strip (npu_edge_pins.tcl), moved by the width of the spine. Left and right: the chain, at the height of its pins in npu_link_host.
set x0 5.184
set ::env(PINS) /tmp/npu_flash_end_pins.txt
set f [open $::env(PINS) w]
set a [expr {$x0 + 103.248}]
foreach {lo hi from} {0.6 205.0 0 230.0 434.8 1024} {
  set line "top M5 [expr {$a + $lo}] [expr {$a + $hi}]"
  for {set i $from} {$i < $from + 1024} {incr i 32} { append line " r_lp_data\[$i:[expr {$i + 31}]\] r_pl_data\[$i:[expr {$i + 31}]\]" }
  puts $f $line
}
puts $f "top M5 [expr {$a + 206.0}] [expr {$a + 229.0}] r_lp_valid r_lp_irdy r_pl_trdy r_pl_valid r_pl_error r_lp_state_req r_pl_state_sts r_pl_stallreq r_lp_stallack r_pl_inband_pres r_pl_clk_req r_lp_clk_ack r_lp_wake_req r_pl_wake_ack r_lp_linkerror r_pl_trainerror"
puts $f "top M5 560.0 630.0 r_lp_cfg r_lp_cfg_vld r_pl_cfg_crd r_pl_cfg r_pl_cfg_vld r_lp_cfg_crd phy_rst_n"
set y [expr {86.4 + 1021.248 + 1.296}]                          ;# lower edge of npu_link_host
foreach {side in out} {left i o right o i} { puts $f "$side M4 [expr {$y + 30.0}] [expr {$y + 50.0}] cs_v_$in cs_$in ca_v_$out ca_$out irq_$out" }
puts $f "bottom M7 3.02 3.03 clk"                                 ;# straight above the pins of npu_spine (npu_spine_pins.tcl)
puts $f "bottom M5 3.37 3.375 rst_n"
set ::joint_x $x0
source /proj/flow/npu_edge_pins.tcl
strip_joint $f bottom {{l_v[0] l_d[0:511]} {l_v[1] l_d[512:1023]} {l_v[2] l_d[1024:1535]} {l_v[3] l_d[1536:2047]}} {} {} um {lc cu_k cu_d[0:52]} {cu_d[53:127]}          ;# the wires of dm: 40 of the orders, 131 of what copies write (npu_channel)
close $f
source /proj/flow/pins_window.tcl
joints_place
