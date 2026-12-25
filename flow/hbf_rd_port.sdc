# The crossbar stands in the middle of the core, up to 270 um from a port (about 160 ps of wire at 0.60 ps/um, TT):
# its pins get 40 % of the period outside, the data of the page buffers 30 % (a register behind 200 um of wire).
set xb_out [get_ports {bq_valid bq_b* bq_beat* bq_last lq_valid lq_page* lq_stage* lq_batch}]
set xb_in  [get_ports {bq_ready lq_ready lr_valid lr_ok lr_e pgo* fl_*}]
set_output_delay [expr {0.40 * $clk_period}] -clock io $xb_out
set_input_delay  [expr {0.40 * $clk_period}] -clock io $xb_in
set_input_delay  [expr {0.30 * $clk_period}] -clock io [get_ports {bd_*}]
