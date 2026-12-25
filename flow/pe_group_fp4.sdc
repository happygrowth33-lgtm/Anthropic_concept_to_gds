# Activations come out of a memory and cross the lanes in the same cycle.
set_input_delay [expr {0.40 * $clk_period}] -clock io [get_ports {x_i[*] sx_i[*]}]
# Weights, control and results come from the last row of a group like this one: a row macro gives them out
# 260 ps after its clock pin at the earliest (_typ.lib). The gap between two groups has room for delay
# buffers, this block has not. $early: at FF they come earlier (constraint.sdc).
set_input_delay -min [expr {0.26 * $clk_period * $early}] -clock io \
    [get_ports {v_i[*] first_i[*] last_i[*] tok_i[*] w_i[*] sw_i[*] yv_i[*] y_i[*]}]
