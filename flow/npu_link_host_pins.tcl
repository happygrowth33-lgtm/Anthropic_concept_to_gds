# Top: opposite the FDI of ucie_adapter_wrap, whose left edge stands 103.248 um behind ours, in its order (pins/ucie_adapter_wrap.txt).
# Bottom: opposite the four read lanes, in the order of pins/npu_rd_lane.txt; left edges at 3.456 um + 159.84 k (npu_flash_end).
set ::env(PINS) /tmp/npu_link_host_pins.txt
set f [open $::env(PINS) w]
foreach {a b from} {103.848 308.248 0 333.248 538.048 1024} {
  set line "top M5 $a $b"
  for {set i $from} {$i < $from + 1024} {incr i 32} { append line " lp_data\[$i:[expr {$i + 31}]\] pl_data\[$i:[expr {$i + 31}]\]" }
  puts $f $line
}
puts $f "top M5 309.248 332.248 pl_valid pl_flit_cancel pl_trdy pl_stallreq pl_state_sts pl_inband_pres pl_clk_req pl_wake_ack pl_rx_active_req lp_valid lp_irdy lp_stallack lp_state_req lp_wake_req lp_clk_ack lp_rx_active_sts lp_linkerror"
foreach p {0 1 2 3} {
  proc at {w} { upvar p p; format %.3f [expr {3.456 + 159.84 * $p + $w}] }
  set d [expr {512 * $p}]
  puts $f "bottom M5 [at 7.0] [at 66.0] r_data\[$d:[expr {$d + 255}]\]"
  puts $f "bottom M5 [at 66.2] [at 92.8] ar_valid\[$p\] ar_ready\[$p\] ar_addr{4}@$p ar_len{4}@$p ar_id{4}@$p ar_user{4}@$p r_valid\[$p\] r_id{4}@$p r_user{4}@$p b_valid\[$p\] b_user{4}@$p b_resp{4}@$p b_id{4}@$p wr_free_a\[$p\] wr_free_w\[$p\] wr_v\[$p\] wr_d{4}@$p wr_a\[$p\] ev_v\[$p\] ev{4}@$p"
  puts $f "bottom M5 [at 93.0] [at 152.0] r_data\[[expr {$d + 256}]:[expr {$d + 511}]\]"
  puts $f "bottom M5 [at 153.0] [at 157.0] r_resp{4}@$p r_last\[$p\]"
}
foreach {side in out} {left i o right o i} {
  puts $f "$side M4 30.0 50.0 cs_v_$in cs_$in ca_v_$out ca_$out irq_$out"
}
puts $f "left  M6 66.0 72.0 rst_n clk"
# npu_link_csr stands beside the adapter, above our right end
puts $f "top M5 556.0 626.0 xs_v xs xa_v xa x_irq link_rst_n adp_on link_ready link_down link_error"
close $f
source /proj/flow/pins_window.tcl
