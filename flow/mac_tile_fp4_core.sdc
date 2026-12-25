# The memory of the activations needs a good third of the cycle to answer; the rest is for the
# way through four lanes.
set_input_delay [expr {0.35 * $clk_period}] -clock io [get_ports {x_rdata[*]}]
# After a reset nothing arrives for eight cycles: the registers may leave it up to three cycles apart.
set_multicycle_path -setup 4 -from [get_ports rst_n]
set_multicycle_path -hold 3 -from [get_ports rst_n]
# The neighbours in the strip tick 150 ps before the tile (npu_spine). Times after the tick of the tile, typical corner:
# weights and markers come out of registers of npu_edge, results and addresses leave from registers beside their pins.
set_input_delay 400 -clock io [get_ports {w_data[*] w_valid seg_valid seg_tag[*] seg_first[*] seg_groups[*] seg_units[*] seg_x[*] seg_tok[*] cfg_s32}]
set_output_delay 700 -clock io [get_ports {y_data[*] y_valid y_tag[*] y_grp[*] y_row[*]}]
set_output_delay 800 -clock io [get_ports {x_re[*] x_raddr[*]}]
