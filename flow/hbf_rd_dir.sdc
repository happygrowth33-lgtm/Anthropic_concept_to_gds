# Crossbar and the look-up of the sense unit stand in the band above the directories, up to 270 um away: 40 % of the period
# outside at those pins. np_*, wr_busy come straight from the registers in the middle of the field (NP_Q = 0): 30 %.
set_output_delay [expr {0.40 * $clk_period}] -clock io [get_ports {la_* g1_* g2_info pgo* fl_* ck_valid ck_b* ck_row* any_held ev_batch}]
set_input_delay  [expr {0.40 * $clk_period}] -clock io [get_ports {l1_* lr_void* ck_take kr_* cfg_gather go_all}]
set_input_delay  [expr {0.30 * $clk_period}] -clock io [get_ports {np_* wr_busy*}]
