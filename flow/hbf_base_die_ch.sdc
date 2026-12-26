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
if {![info exists early]} { set early 1.0 }
# Every name below starts with ch_: whoever sources this file has short names of its own (signoff.tcl once lost $r.spef that way). Not in a procedure:
# read_sdc of this OpenROAD stops at an exception with braces inside one (sdc_file_line takes the command for a list).
create_clock -name ref -period 10000 [get_ports refclk]
set ch_ref_i [get_ports {aon_rst_n sb_rst_n adp_on link_on ch_on adp_rst_n link_rst_n ch_rst_n aq_ack aq_rdata* cold lived tj*}]
set ch_ref_o [get_ports {rq_valid rq_type* quiet part_rst_n* aq_valid aq_we aq_addr* aq_wdata* run fatal stopped tables_ok awake cattrip light shutdown}]
set_input_delay  5500 -clock ref $ch_ref_i                 ;# up to 5 mm from the middle of the die
set_output_delay 5500 -clock ref $ch_ref_o
# Loads and edges at the seams, agreed with the parts of the die around the strip: an output drives 30 fF, below the strip the pin of a macro at the
# seam (3 fF); every input edge takes 60 ps
set_load 30 [all_outputs]
set_load 3 [get_ports {nc_valid* nc_op* nc_plane* nc_row* nc_lvl* nd_* ni_*}]
set_input_transition 60 [all_inputs -no_clocks]
# Core dies: the clock goes along with the signals (pins_clk). Agreed with the registers below the strip, ps after the edge of pins_clk that
# crosses the lower edge: the valid of ni and nd 50 .. 450, reset 50 .. 500, commands 50 .. 650; what comes up 250 .. 310, nq_valid 240 .. 280,
# nc_ready 270 .. 340, nq_data 300 .. 380. The earliest times were measured at TT; $early (constraint.sdc) makes them earlier at FF.
# ni, nd: there 100 ps before the FALLING edge of pins_clk and unchanged for 300 ps after it. Measured on the finished hbf_die_pins with extracted wires: 94, 72 and 96 ps
# before it at TT, SS and FF, 231, 296 and 195 ps after it. With a clock that is high for half the period that means -200 .. 400 ps after the rising edge.
set ch_dies {}
foreach ch_c {0 1} {
  create_generated_clock -name pins$ch_c -source [get_ports lclk] -divide_by 1 [get_ports "pins_clk\[$ch_c\]"]
  lappend ch_dies pins$ch_c
}
set_clock_latency $io_latency [get_clocks $ch_dies]
proc bits {name c n} { set l {}; for {set i [expr {$c * $n}]} {$i < ($c + 1) * $n} {incr i} { lappend l "$name\[$i\]" }; return $l }
foreach ch_c {0 1} {
  set ch_down [concat [bits ni_data $ch_c 1152] [bits ni_plane $ch_c 7] [bits ni_beat $ch_c 5] [bits nd_plane $ch_c 7] [bits nd_beat $ch_c 5] [bits nd_free $ch_c 1]]
  set ch_cmd  [concat [bits nc_valid $ch_c 1] [bits nc_op $ch_c 3] [bits nc_plane $ch_c 7] [bits nc_row $ch_c 17] [bits nc_lvl $ch_c 3]]
  set ch_up   [bits nr_ready $ch_c 1]
  for {set ch_p $ch_c} {$ch_p < 128} {incr ch_p 2} { foreach ch_s {np_data np_idle np_fail} { lappend ch_up "$ch_s\[$ch_p\]" } }
  # ni, nd: the macro below takes them with the FALLING edge, and that one comes out of the strip's tree later than half a period (see the head)
  set_output_delay -max 100 -clock_fall -clock pins$ch_c [get_ports $ch_down]
  set_output_delay -min -300 -clock_fall -clock pins$ch_c [get_ports $ch_down]
  foreach {ch_first ch_late ch_ports} [list 50 450 [concat [bits ni_valid $ch_c 1] [bits nd_valid $ch_c 1]] 50 500 [bits pins_rst_n $ch_c 1] 50 650 $ch_cmd] {
    set_output_delay -max [expr {$clk_period - $ch_late}] -clock pins$ch_c [get_ports $ch_ports]
    set_output_delay -min [expr {-($ch_first)}] -clock pins$ch_c [get_ports $ch_ports]
  }
  foreach {ch_first ch_late ch_ports} [list 250 310 $ch_up 240 280 [bits nq_valid $ch_c 1] 270 340 [bits nc_ready $ch_c 1] 300 380 [bits nq_data $ch_c 1152]] {
    set_input_delay -max $ch_late -clock pins$ch_c [get_ports $ch_ports]
    set_input_delay -min [expr {$ch_first * $early}] -clock pins$ch_c [get_ports $ch_ports]
  }
}
# These pins have no neighbour that ticks with us, their budgets above count and not the fifth of the period of signoff.tcl
set own_pins [get_ports {ni_* nd_* nc_* nq_* np_* nr_* pins_rst_n*}]
# Every signal between lclk and refclk passes a synchroniser or stands still long before it is looked at (hbf_sync*, tb/hbf_die/cdc.py). The two
# resets that begin without a clock end in the first flip-flop of an hbf_sync_rst; nothing goes from refclk to the PHY or the core dies.
source /proj/flow/sync_rules.tcl
sync_rules clk ref
set_false_path -from [get_ports {aon_rst_n sb_rst_n lived}] -to [get_clocks clk]
set_clock_groups -asynchronous -group [list io pins0 pins1] -group ref
# reset chains (hbf_rst_way): register i of a chain may see the end of the reset up to i cycles late, only zeros arrive there before
foreach {ch_i ch_name} {1 s\[1\] 2 s\[2\] 3 s\[3\] 4 q} {
  set ch_r [get_pins -quiet -hierarchical "*u_rst_*/${ch_name}\$*/RESETN"]
  if {[llength $ch_r]} { set_multicycle_path -setup [expr {$ch_i + 1}] -to $ch_r; set_multicycle_path -hold $ch_i -to $ch_r }
}
# Write cores and link: up to four cycles until every register has seen the end of the reset, nothing moves before the first command, in the link not
# for eight cycles (hbf_wr_cores.sdc, hbf_link_dev.sdc: their own layouts have the same rule)
foreach ch_u {u_channel.u_dat u_channel.u_ctl u_channel.u_blk u_link} {
  set_multicycle_path -setup 4 -to [get_pins $ch_u/rst_n]; set_multicycle_path -hold 3 -to [get_pins $ch_u/rst_n]
}
# hbf_csr_job (in hbf_mgt) sets ad_op in the cycle before ad_valid and looks at ad_ready only while ad_valid is 1 (assertion a_ad_op in hbf_channel.sv)
foreach {ch_kind ch_n} {setup 2 hold 1} { set_multicycle_path -$ch_kind $ch_n -through [get_pins u_channel.u_mgt/ad_op*] -through [get_pins u_channel.u_blk/ad_ready] }
# The flow repairs hold at TT only. At SS the delay cells in the clock of the strip slow down more (1.36) than the tree inside hbf_rd_core (1.30): what
# goes from it to hbf_mgt and hbf_blk then misses 60 ps more, its late registers behind nq_data 40 ps more. Asked for at TT, only in the layout.
if {!([info exists ::env(CORNER)] && $::env(CORNER) in {TT SS FF})} {
  set_clock_uncertainty -hold 60 [get_pins {u_channel.u_mgt/clk u_channel.u_blk/clk}]
  set_clock_uncertainty -hold 40 [get_pins u_channel.u_rd/clk]
}
# Sign-off (CORNER is TT, SS or FF; the flow itself says TC): all trees are real. The registers of the PHY have to tick with those of the adapter behind the RDI pins: that is the arrival
# of lclk at the adapter plus the depth of the tree inside it at this corner (lay/chan/libsum.py -d).
if {[info exists ::env(CORNER)] && $::env(CORNER) in {TT SS FF}} {
  set_propagated_clock [get_clocks {clk ref pins0 pins1}]
  set ch_f [open /proj/flow/hbf_base_die_ch_depths_$::env(CORNER).txt]; set ch_inner 0
  foreach ch_l [split [read $ch_f] "\n"] { if {[lindex $ch_l 0] eq "ucie_adapter_wrap"} { set ch_inner [lindex $ch_l 1] } }; close $ch_f
  set ch_tick [expr {[get_property [get_pins u_adapter/clk] arrival_max_rise] + $ch_inner}]
  puts [format "RDI registers tick %.1f ps after lclk at the pin (%.1f of it inside the adapter)" $ch_tick $ch_inner]
  set_clock_latency $ch_tick [get_clocks io]
  # resets, switches and levels stand still while data move
  set_power_activity -input_ports [get_ports {aon_rst_n sb_rst_n adp_rst_n link_rst_n ch_rst_n adp_on link_on ch_on}] -activity 0 -duty 1
  set_power_activity -input_ports [get_ports {cold lived tj*}] -activity 0 -duty 0
}
