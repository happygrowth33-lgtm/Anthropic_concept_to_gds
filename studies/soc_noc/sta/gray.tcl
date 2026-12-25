set plat /OpenROAD-flow-scripts/flow/platforms/asap7
set l $plat/lib/NLDM/asap7sc7p5t
set libs [list {*}[glob ${l}_{AO,OA,SIMPLE}_RVT_TT_nldm_211120.lib.gz] ${l}_INVBUF_RVT_TT_nldm_220122.lib.gz ${l}_SEQ_RVT_TT_nldm_220123.lib]
foreach f $libs { read_liberty $f }
read_db /syn/out/noc_gray_fifo_asap7_1000_W128/results/asap7/noc_gray_fifo/base/1_synth.odb
create_clock -name rd -period 1000 [get_ports clk]
create_clock -name wr -period 1010 [get_ports clk_i]
set_clock_latency 700 [get_clocks rd]
set from [get_cells wg[*]*]
set to   [get_cells wg_s[*]*]
puts "from [llength $from] to [llength $to]"
proc show {t} { puts "== $t"; set pe [find_timing_paths -path_delay max -from [get_clocks wr] -to [get_clocks rd] -group_path_count 2000 -endpoint_path_count 1]; puts "setup paths wr->rd: [llength $pe]"
  if {[llength $pe]} { puts "worst slack [get_property [lindex $pe 0] slack]" }
  report_checks -from $::from -to $::to -path_delay max -format full -digits 1
  set pe [find_timing_paths -path_delay min -from [get_clocks wr] -to [get_clocks rd] -group_path_count 2000 -endpoint_path_count 1]; puts "hold paths wr->rd: [llength $pe]"
  if {[llength $pe]} { puts "worst hold slack [get_property [lindex $pe 0] slack]" } }
show "two clocks, nothing said about them"
set_max_delay 700 -ignore_clock_latency -from $from -to $to
set_min_delay 0 -ignore_clock_latency -from $from -to $to
show "pointers: set_max_delay 700 and set_min_delay 0, clock latency ignored"
set_clock_groups -asynchronous -group rd -group wr
show "the same with set_clock_groups -asynchronous on top"
exit
