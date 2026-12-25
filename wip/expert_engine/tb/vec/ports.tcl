# Paths of a synthesised unit that run from an input port to an output port without a register.
# Started by tb/vec/synth.py; prints one line per output reached, then their number.
set l $::env(PLATFORM)/lib/NLDM/asap7sc7p5t
foreach f [list {*}[glob ${l}_{AO,OA,SIMPLE}_RVT_TT_nldm_211120.lib.gz] ${l}_INVBUF_RVT_TT_nldm_220122.lib.gz ${l}_SEQ_RVT_TT_nldm_220123.lib] { read_liberty $f }
set r /work/results/asap7/$::env(BLOCK)/base/1_synth
read_db $r.odb
read_sdc $r.sdc
set paths [find_timing_paths -path_delay max -from [all_inputs -no_clocks] -to [all_outputs] -group_path_count 10000 -endpoint_path_count 1]
foreach p $paths { puts "port path [get_full_name [get_property $p startpoint]] -> [get_full_name [get_property $p endpoint]]" }
puts "ports_to_ports = [llength $paths]"
