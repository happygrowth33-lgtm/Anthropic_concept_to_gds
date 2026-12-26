# npu_hbm_end: wraps hbf_wr_cores_pre_cts.tcl and allows >20% hold buffers because all 2,048 hw_d[2047:0] inputs feed RAM wdata directly
# with joint_in -min -40 ps + 50 ps RAM hold + 30 ps margin (37.7% utilization leaves ample room for hold padding).
source /proj/flow/hbf_wr_cores_pre_cts.tcl
if {[llength [info commands repair_timing_helper]] && ![llength [info commands hbm_orig_repair_timing_helper]]} {
  rename repair_timing_helper hbm_orig_repair_timing_helper
  proc repair_timing_helper {args} { hbm_orig_repair_timing_helper -max_buffer_percent 80 {*}$args }
}
