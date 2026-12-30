# Isolated retry of the same two-bank placement. Keep the project hold and setup margins.
source /proj/flow/npu_hbm_end_pre_cts.tcl
if {![llength [info commands hbm_orig_repair_timing_helper]]} {error "missing HBM repair hook"}
rename repair_timing_helper {}
proc repair_timing_helper {args} { hbm_orig_repair_timing_helper -max_buffer_percent 95 {*}$args }
puts "PAIR_CTS_CAP 95"
