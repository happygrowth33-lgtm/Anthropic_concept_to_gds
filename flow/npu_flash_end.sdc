# npu_flash_end. The PHY: 200 ps in it and 450 ps for the band between modules and strips, as at the other end of the link (base die)
set_input_delay  650 -clock io [get_ports r_pl_*]
set_output_delay 650 -clock io [get_ports r_lp_*]
set_input_delay  [expr {0.42 * $clk_period}] -clock io [get_ports {cs_v_i cs_i* ca_v_i ca_i* irq_i}]            ;# as in npu_link_host.sdc
set_output_delay [expr {0.60 * $clk_period}] -clock io [get_ports {cs_v_o cs_o* ca_v_o ca_o* irq_o}]
source /proj/flow/npu_joint.sdc
joint_out 280 {l_v*}
joint_out 500 {l_d* um*}
joint_in  500 {lc* cu_k* cu_d*}
source /proj/flow/npu_cores.sdc
# The resets spread within some cycles; whatever could start by itself is held until 16 cycles after them (npu_link_csr).
foreach p {u_adapter/rst_n u_link/rst_n u_link/link_rst_n u_rd.lane*u_lane/rst_n} { set r [get_pins -quiet $p]; if {[llength $r]} { set_multicycle_path 4 -setup -to $r; set_multicycle_path 3 -hold -to $r } }
set_output_delay 0 -clock io [get_ports phy_rst_n]
set_false_path -to [get_ports phy_rst_n]
if {[info exists ::env(CORNER)] && $::env(CORNER) in {TT SS FF}} { set_propagated_clock [get_clocks clk] }
