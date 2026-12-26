# The reference clock goes through this block as one wire of the bundles; it is no data. Levels from the channels end in synchronisers.
set_false_path -from [get_ports {a_all[42] a_all[85]}]
set_false_path -hold -from [get_ports {b_rsp* b_up*}]
# Pins that move at any time: resets that end in hbf_sync_rst, straps and sensors that end in synchronisers.
set_false_path -from [get_ports {por_n vdd_ok strap* ts*}]
