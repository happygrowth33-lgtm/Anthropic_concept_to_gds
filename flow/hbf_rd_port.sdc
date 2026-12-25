# Budgets of the ways of hbf_rd_core that begin or end here, in parts of 900 ps, seen from the clock behind our tree (the core has the
# same tick). 0.77 ps per um of wire with repeaters (TT, measured); the crossbar stands in the middle, up to 270 um away.
proc out_after {part pins} { set_output_delay [expr {$part * $::clk_period}] -clock io [get_ports $pins] }
proc in_after  {part pins} { set_input_delay  [expr {$part * $::clk_period}] -clock io [get_ports $pins] }
# question and answer of an arbiter in one cycle: out within 230 (beats) or 290 ps (look-ups), 210 ps there, arbiter 100 ps, 210 ps back
out_after 0.74 {bq_valid bq_b* bq_beat* bq_last}
in_after  0.78 {bq_ready}
out_after 0.68 {lq_valid lq_page* lq_stage* lq_batch}
in_after  0.78 {lq_ready}
in_after  0.50 {lr_valid lr_ok lr_e}
# from the directories, up to 430 um away; data of the page buffers behind a register and the last multiplexer
in_after  0.62 {pgo*}
in_after  0.45 {bd_*}
# memories above: 250 ps from their clock to the data, 50 ps set-up, up to 110 um of wire
in_after  0.38 {ls_rdata* id_ar_q* id_r_q*}
# AXI: 200 ps for the neighbour of the core and 110 um of wire past the memories
in_after  0.32 {ar_valid ar_id* ar_addr* ar_len* ar_user* r_ready}
out_after 0.32 {ar_ready r_valid r_id* r_data* r_resp* r_last r_user*}
# throttling and idle stand up to 430 um away
in_after  0.45 {refuse}
out_after 0.45 {idle}
