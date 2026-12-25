# lclk side (RDI): the neighbours use 200 ps each at their pins, 600 are left here. The clock itself has to be there early.
# Reference clock side: 10 ns; 1.2 ns are allowed for the 1.3 mm through the macro, so that the farthest channel gets its
# signals 5 ns after they have left the middle of the die.
set_output_delay 550 -clock io [get_ports s_lclk*]
create_clock -name ref -period 10000
set far_i [get_ports {m_all* m_cmd* f_rsp* s_rsp*}]
set far_o [get_ports {f_all* f_cmd* m_rsp* s_all* s_cmd* p_sb_rst_n* p_mb_rst_n*}]
unset_input_delay  -clock io $far_i
unset_output_delay -clock io $far_o
set_input_delay  0    -clock ref $far_i
set_output_delay 8800 -clock ref $far_o
