# Strip of one channel. clk is lclk (1 GHz), ref the reference clock of the always-on part. Pins of the PHY side (RDI): 20 % of the period
# belong to the neighbour, whose registers have to tick with ours, that is IO_LATENCY after lclk at the pin.
if {![info exists clk_period]} {                        ;# called without constraint.sdc in front of it
  current_design $::env(DESIGN_NAME)
  set clk_period $::env(CLK_PS)
  set io_latency [expr {[info exists ::env(IO_LATENCY)] && $::env(IO_LATENCY) ne "" ? $::env(IO_LATENCY) : 0}]
  create_clock -name clk -period $clk_period [get_ports lclk]
  create_clock -name io -period $clk_period
  set_clock_latency $io_latency [get_clocks {clk io}]
  set_input_delay  [expr {0.2 * $clk_period}] -clock io [get_ports r_pl_*]
  set_output_delay [expr {0.2 * $clk_period}] -clock io [get_ports r_lp_*]
}
create_clock -name ref -period 10000 [get_ports refclk]
set ref_i [get_ports {aon_rst_n sb_rst_n adp_on link_on ch_on adp_rst_n link_rst_n ch_rst_n aq_ack aq_rdata* cold tj*}]
set ref_o [get_ports {rq_valid rq_type* quiet part_rst_n* aq_valid aq_we aq_addr* aq_wdata* run fatal stopped tables_ok cattrip light shutdown}]
set_input_delay  5500 -clock ref $ref_i                 ;# up to 5 mm from the middle of the die
set_output_delay 5500 -clock ref $ref_o
# Core dies: the clock goes along with the signals (pins_clk). Agreed with the registers below the strip, ps after the edge of pins_clk that
# crosses the lower edge: ni, nd, reset 50 .. 500, commands 50 .. 650, what comes up 100 .. 350.
set dies {}
foreach c {0 1} {
  create_generated_clock -name pins$c -source [get_ports lclk] -divide_by 1 [get_ports "pins_clk\[$c\]"]
  lappend dies pins$c
}
set_clock_latency $io_latency [get_clocks $dies]
proc bits {name c n} { set l {}; for {set i [expr {$c * $n}]} {$i < ($c + 1) * $n} {incr i} { lappend l "$name\[$i\]" }; return $l }
foreach c {0 1} {
  set down [concat [bits ni_data $c 1152] [bits ni_valid $c 1] [bits ni_plane $c 7] [bits ni_beat $c 5] [bits nd_valid $c 1] [bits nd_plane $c 7] [bits nd_beat $c 5] [bits nd_free $c 1] [bits pins_rst_n $c 1]]
  set cmd  [concat [bits nc_valid $c 1] [bits nc_op $c 3] [bits nc_plane $c 7] [bits nc_row $c 17] [bits nc_lvl $c 3]]
  set up   [concat [bits nq_data $c 1152] [bits nq_valid $c 1] [bits nr_ready $c 1] [bits nc_ready $c 1]]
  for {set p $c} {$p < 128} {incr p 2} { foreach s {np_data np_idle np_fail} { lappend up "$s\[$p\]" } }
  set_output_delay -max [expr {$clk_period - 500}] -clock pins$c [get_ports $down]
  set_output_delay -min -50 -clock pins$c [get_ports $down]
  set_output_delay -max [expr {$clk_period - 650}] -clock pins$c [get_ports $cmd]
  set_output_delay -min -50 -clock pins$c [get_ports $cmd]
  set_input_delay  -max 350 -clock pins$c [get_ports $up]
  set_input_delay  -min 100 -clock pins$c [get_ports $up]
}
# Every signal between the two clocks passes a synchroniser or stands still long before it is looked at (hbf_sync*, tb/hbf_die/cdc.py)
set_clock_groups -asynchronous -group [list clk io pins0 pins1] -group ref
# reset chains (hbf_rst_way): register i of a chain may see the end of the reset up to i cycles late, only zeros arrive there before
foreach i {1 2 3 4} {
  set r [get_pins -quiet -hierarchical "*u_rst_*s\[$i\]*/RESETN"]
  if {[llength $r]} { set_multicycle_path -setup [expr {$i + 1}] -to $r; set_multicycle_path -hold $i -to $r }
}
