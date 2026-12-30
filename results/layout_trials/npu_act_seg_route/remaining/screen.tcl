# Calculate TT transitions using the saved guide database, with all unrelated SPEF records.
# No step of the design flow is modified. This is an intentionally incomplete RC screen.
set n $::env(EXPECT)
if {$n ni {0 2763 3107}} {error "unknown case"}
source /tmp/diag/libraries.tcl
read_db /tmp/layout/input.odb
set top [ord::get_db_block]
if {[$top getName] ne "npu_act_seg"} {error "wrong design"}
set ::env(DESIGN_NAME) npu_act_seg
set ::env(CLK_PS) 1000
set ::env(IO_LATENCY) 477.4
source /proj/flow/constraint.sdc
set_propagated_clock [get_clocks clk]
set_input_transition 40 [all_inputs]
read_spef /tmp/layout/projected.spef
puts "SCREEN_TT $n"
report_parasitic_annotation
report_worst_slack -max -digits 3
report_worst_slack -min -digits 3
report_check_types -max_slew -violators -digits 1
puts "COMPLETE_SCREEN_TT $n"
