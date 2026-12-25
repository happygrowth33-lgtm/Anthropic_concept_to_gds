# Clock outputs are compared with each other, not with a clock (lay/npu/way_model.py); reset: four cycles, attn_trunk.sv
set_false_path -to [get_ports {ck_* zero*}]
set_multicycle_path 4 -setup -to [get_ports {rn_*}]
set_multicycle_path 3 -hold  -to [get_ports {rn_*}]
# sums: 330 ps after the tick out of a group (attn_group.sdc), then once up through a turn; out here so that 80 um are left to the head
set_input_delay  430 -clock io [get_ports {g_*_i*}]
set_output_delay 390 -clock io [get_ports {g_*_o*}]
set_load 12 [get_ports {ck_*}]
set_load 25 [get_ports {rn_* g_*_o*}]
source /proj/flow/npu_cores.sdc
