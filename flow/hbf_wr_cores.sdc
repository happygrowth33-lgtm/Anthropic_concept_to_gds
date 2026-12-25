# The reset may take up to four cycles to every register: after it nothing moves until the first command of hbf_boot, and counters that
# run by themselves may start anywhere.
set_multicycle_path 4 -setup -from [get_ports rst_n]
set_multicycle_path 3 -hold  -from [get_ports rst_n]
