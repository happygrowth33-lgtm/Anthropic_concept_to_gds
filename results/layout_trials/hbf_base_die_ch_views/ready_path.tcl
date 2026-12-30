read_lef -tech /OpenROAD-flow-scripts/flow/platforms/asap7/lef/asap7_tech_1x_201209.lef
set c $::env(CORNER)
foreach name {hbf_boot hbf_blk} {
  read_lef -library /tmp/views/$name/$name.lef
  read_liberty /tmp/views/$name/${name}_$c.lib.gz
}
read_verilog /tmp/code/ready_path.v
link_design ready_path
create_clock -name clk -period 1000 [get_ports clk]
set_clock_latency 1850 [get_clocks clk]
set_clock_uncertainty -hold 60 [get_pins response/clk]
report_units
set launch [get_pins launch/own]
set ready [get_pins response/tb_ready]
foreach per_net {0.0 1.48308} {
  if {$per_net>0} {
    set_load -wire_load $per_net [get_nets {own tb_ready}]
  }
  puts "READY $c $per_net"
  report_checks -through $launch -through $ready -path_delay max -fields {capacitance slew fanout nets} -digits 4
}
