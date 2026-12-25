# Period in ps (ASAP7 and GT2N liberty both use ps). 20% of the cycle at each pin.
# IO_LATENCY: delay of our clock tree. The registers on the other side of a pin have a tree as
# deep as ours; their clock is "io", and clk has the same delay until its tree is built.
# CLK_PORT: name of the port of our clock, when it is not clk (strip: lclk); the clock itself is always called clk.
current_design $::env(DESIGN_NAME)
set clk_period $::env(CLK_PS)
set io_latency [expr {[info exists ::env(IO_LATENCY)] && $::env(IO_LATENCY) ne "" ? $::env(IO_LATENCY) : 0}]
create_clock -name clk -period $clk_period [get_ports [expr {[info exists ::env(CLK_PORT)] && $::env(CLK_PORT) ne "" ? $::env(CLK_PORT) : "clk"}]]
create_clock -name io -period $clk_period
set_clock_latency $io_latency [get_clocks {clk io}]
set data_in [all_inputs -no_clocks]
set_input_delay  [expr {0.2 * $clk_period}] -clock io $data_in
set_output_delay [expr {0.2 * $clk_period}] -clock io [all_outputs]
if {[file exists /proj/flow/$::env(DESIGN_NAME).sdc]} { source /proj/flow/$::env(DESIGN_NAME).sdc }
