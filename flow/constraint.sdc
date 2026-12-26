# Period in ps (ASAP7 and GT2N liberty both use ps). 20% of the cycle at each pin.
# IO_LATENCY: delay of our clock tree. The registers on the other side of a pin have a tree as
# deep as ours; their clock is "io", and clk has the same delay until its tree is built.
current_design $::env(DESIGN_NAME)
set clk_period $::env(CLK_PS)
set io_latency [expr {[info exists ::env(IO_LATENCY)] && $::env(IO_LATENCY) ne "" ? $::env(IO_LATENCY) : 0}]
create_clock -name clk -period $clk_period [get_ports clk]
create_clock -name io -period $clk_period
set_clock_latency $io_latency [get_clocks {clk io}]
set clk_uncert_setup [expr {[info exists ::env(CLK_UNCERT_SETUP)] && $::env(CLK_UNCERT_SETUP) ne "" ? $::env(CLK_UNCERT_SETUP) : 40}]
set clk_uncert_hold  [expr {[info exists ::env(CLK_UNCERT_HOLD)]  && $::env(CLK_UNCERT_HOLD)  ne "" ? $::env(CLK_UNCERT_HOLD)  : 20}]
set ocv_early        [expr {[info exists ::env(OCV_EARLY)]        && $::env(OCV_EARLY)        ne "" ? $::env(OCV_EARLY)        : 0.95}]
set ocv_late         [expr {[info exists ::env(OCV_LATE)]         && $::env(OCV_LATE)         ne "" ? $::env(OCV_LATE)         : 1.05}]
if {$clk_uncert_setup > 0} { set_clock_uncertainty -setup $clk_uncert_setup [all_clocks] }
if {$clk_uncert_hold  > 0} { set_clock_uncertainty -hold  $clk_uncert_hold  [all_clocks] }
if {$ocv_early != 1.0}     { set_timing_derate -early $ocv_early }
if {$ocv_late  != 1.0}     { set_timing_derate -late  $ocv_late  }
set data_in [all_inputs -no_clocks]
set_input_delay  [expr {0.2 * $clk_period}] -clock io $data_in
set_output_delay [expr {0.2 * $clk_period}] -clock io [all_outputs]
if {[file exists /proj/flow/$::env(DESIGN_NAME).sdc]} { source /proj/flow/$::env(DESIGN_NAME).sdc }
