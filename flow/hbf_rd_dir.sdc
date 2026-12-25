# Budgets of the ways of hbf_rd_core that begin or end here, in parts of 900 ps, seen from the clock behind our tree (the core has the
# same tick). 0.77 ps per um of wire with repeaters (TT, measured).
proc out_after {part pins} { set_output_delay [expr {$part * $::clk_period}] -clock io [get_ports $pins] }
proc in_after  {part pins} { set_input_delay  [expr {$part * $::clk_period}] -clock io [get_ports $pins] }
# an answer goes to the crossbar and, as lr_void, back to all four directories in the same cycle: 430 um and an OR in between
out_after 0.76 {la_valid la_ok la_e la_port*}
in_after  0.54 {lr_void*}
in_after  0.40 {l1_* g1_*}
out_after 0.60 {g2_info*}
# state of the page buffers for all four ports, up to 430 um
out_after 0.76 {pgo*}
# look-up of a block in the band above, its answer from the right edge of the core (200 ps outside, 430 um)
out_after 0.55 {ck_valid ck_b* ck_row* any_held ev_batch}
in_after  0.50 {ck_take cfg_gather go_all}
in_after  0.60 {kr_*}
# ways across the field of the page buffers, 1.4 mm in two cycles, the register between them as low as it can be
out_after 0.55 {sn_valid sn_b* sn_row* sn_lvl* xf_valid xf_b* xf_row* xf_lvl*}
out_after 0.70 {rd_lat* rd_pend*}
in_after  0.62 {np_* wr_busy* sn_take xf_take fe_* dd_*}
