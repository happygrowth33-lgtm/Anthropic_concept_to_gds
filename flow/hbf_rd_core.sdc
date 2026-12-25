# rst_n only clears registers at once: their release comes two cycles later as data out of the registers at the pin
# (hbf_rd_core.sv, rs_sync), so the moment of its rising edge does not matter anywhere.
set_false_path -from [get_ports rst_n]
# In the sign-off (CORNER is set, the tree is real) the neighbours' clock comes when our registers at the pins tick: 850 ps after the clock pin at TT (CS_PINS in
# hbf_rd_core.mk), not at the mean of the tree, because the memories in the middle tick up to 600 ps earlier. SS and FF as measured on the macros.
if {$io_latency > 0 && [info exists ::env(CORNER)]} { set_clock_latency [expr {850 * [dict get {TT 1.0 SS 1.36 FF 0.77} $::env(CORNER)]}] [get_clocks io] }
