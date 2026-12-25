# Test of flow/corner_hold.tcl on a finished clock tree: DIR=/out/<folder> with now.odb, now.sdc and the measured ways_<corner>.min of ways.sh -> <folder>b/now.odb, to be measured again
set l /OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/asap7sc7p5t; set d $::env(DIR)
foreach f [list {*}[glob ${l}_{AO,OA,SIMPLE}_RVT_TT_nldm_211120.lib.gz] ${l}_INVBUF_RVT_TT_nldm_220122.lib.gz ${l}_SEQ_RVT_TT_nldm_220123.lib] { read_liberty $f }
foreach f [concat [glob /macros/*/views/*_TT.lib] [glob /rams/*_TT.lib]] { read_liberty $f }
read_db $d/now.odb; read_sdc $d/now.sdc; source $::env(WIRES); estimate_parasitics -placement; set_propagated_clock [get_clocks clk]
proc cp_iterm {what} {}; source /proj/flow/clock_sched.tcl; proc cs_measure {corners} { return $::env(DIR) }
source /proj/flow/corner_hold.tcl; corner_hold $::env(CORNERS) $::env(WANT)
file mkdir ${d}b; write_db ${d}b/now.odb; write_sdc -no_timestamp ${d}b/now.sdc; file copy -force $d/branches.txt ${d}b/branches.txt
puts "corner_try: TT set-up [format %.1f [worst_slack -max]] hold [format %.1f [worst_slack -min]]"; exit
