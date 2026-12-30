set l /OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/asap7sc7p5t; set c $::env(CORNER)
foreach f [list {*}[glob ${l}_{AO,OA,SIMPLE}_RVT_${c}_nldm_211120.lib.gz] ${l}_INVBUF_RVT_${c}_nldm_220122.lib.gz ${l}_SEQ_RVT_${c}_nldm_220123.lib] { read_liberty $f }
read_db /work/results/asap7/npu_spine/base/6_final.odb; create_clock -name clk -period 1000 [get_ports clk]; set_propagated_clock [get_clocks clk]; set_input_transition 40 [all_inputs]
create_clock -name io -period 1000; set_output_delay 0 -clock io [all_outputs]; set_input_delay 0 -clock io [get_ports rst_n]; set_load 65 [get_ports ck_t*]; set_load 12 [get_ports {ck_s* ck_a ck_b ck_m ck_h ck_f rn_*}]
read_spef /work/results/asap7/npu_spine/base/6_final.spef
foreach p [concat [get_ports ck_*] [get_ports rn_*]] { foreach e {rise fall} {
  set q [find_timing_paths -path_delay max -${e}_to $p -unconstrained]; set a -; foreach x $q { set a [get_property [lindex [get_property $x points] end] arrival]; break }
  puts "SPINE [get_property $p full_name] $e $a [get_property $p slew_max_$e]" } }
report_check_types -max_slew -max_capacitance -violators -digits 1
puts "DONE $c"
