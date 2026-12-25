# rst_n only clears registers at once: their release comes two cycles later as data out of the registers at the pin
# (hbf_rd_core.sv, rs_sync), so the moment of its rising edge does not matter anywhere.
set_false_path -from [get_ports rst_n]
