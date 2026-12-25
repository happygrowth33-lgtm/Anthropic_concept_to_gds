# Edge of a group, times after the tick (attn_tile): a bus leaves it 330 ps after its register in the middle, 277 um away; the turn between two columns
# (attn_turn) takes 320; so it arrives 650 ps after the tick, and 350 are left to the next register. What comes straight from the group before is earlier.
set_input_delay  650 -clock io [get_ports {v_i b_i* w_i* ld_*_i* dr_*_i* da_v_i da_i* g_*_i*}]
set_output_delay [expr {$::env(CLK_PS) - 330}] -clock io [get_ports {v_o b_o* w_o* ld_*_o* dr_*_o* da_v_o da_o* g_*_o*}]
# stand still while jobs run
set_false_path -from [get_ports {num_i* cfg_*_i*}]
set_false_path -to   [get_ports {num_o* cfg_*_o*}]
source /proj/flow/npu_cores.sdc
