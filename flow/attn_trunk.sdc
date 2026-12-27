# Clock outputs are compared with each other, not with a clock (lay/npu/way_model.py); reset: four cycles, attn_trunk.sv
set_false_path -to [get_ports {ck_* zero*}]
set_multicycle_path 4 -setup -to [get_ports {rn_*}]
set_multicycle_path 3 -hold  -to [get_ports {rn_*}]
# sums: 330 ps after the tick out of a group (attn_group.sdc), then once up through a turn; out here so that 80 um are left to the head
set_input_delay  430 -clock io [get_ports {g_*_i*}]
# attn_head samples these 53 wires on ck_h. Use the propagated clock at
# that port and keep its 390 ps budget through the common pin-budget pass.
set own_pins [get_ports {g_*_o*}]
create_generated_clock -name head -source [get_ports clk] -divide_by 1 [get_ports ck_h]
unset_output_delay -clock io $own_pins
set_output_delay 390 -clock head $own_pins
set_load 12 [get_ports {ck_*}]
set_load 25 [get_ports {rn_* g_*_o*}]
source /proj/flow/npu_cores.sdc
