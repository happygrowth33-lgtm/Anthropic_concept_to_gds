# Delays through a band with the extracted wires, per group of pins, and the limits
set c $::env(C); set l /OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/asap7sc7p5t; set lef /OpenROAD-flow-scripts/flow/platforms/asap7/lef; set b $::env(B)
read_lef $lef/asap7_tech_1x_201209.lef; read_lef $lef/asap7sc7p5t_28_R_1x_220121a.lef
foreach f [concat [glob ${l}_{AO,OA,SIMPLE}_RVT_${c}_nldm_211120.lib.gz] [glob ${l}_INVBUF_RVT_${c}_nldm_220122.lib.gz]] { read_liberty $f }
read_verilog $b/6_final.v; link_design hbf_die_band; read_sdc $b/6_final.sdc; read_spef $b/6_final.spef
foreach k {max_slew max_capacitance} { set x [with_output_to_variable y "report_check_types -$k -violators"]; puts "$c $k: [llength [lsearch -all [split $y \n] *VIOLATED*]] over the limit" }
foreach p {s_lclk* s_pl_data* p_lp_data* p_lp_ctl* s_pl_ctl* s_all* f_all* s_cmd* f_cmd* m_rsp* p_sb_rst_n* p_mb_rst_n*} {
  if {[llength [get_ports -quiet $p]] == 0} { puts "$c $p: no such pin"; continue }
  foreach k {max min} { set x [with_output_to_variable y "report_checks -path_delay $k -to \[get_ports {$p}\] -format full -digits 0"]
    set a($k) ?; foreach line [split $y \n] { if {[regexp {^\s*(-?\d+)\s+data arrival time} $line -> v] && $a($k) eq "?"} { set a($k) $v } }
    set s($k) ?; foreach line [split $y \n] { if {[regexp {^\s*(-?\d+)\s+slack} $line -> v]} { set s($k) $v } } }
  puts "$c $p: arrives $a(min) .. $a(max) ps, slack max $s(max) min $s(min)"
}
report_worst_slack -max; report_worst_slack -min; report_power
exit
