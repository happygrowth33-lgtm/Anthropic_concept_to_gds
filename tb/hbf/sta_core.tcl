# More about the timing of hbf_rd_core than flow/synth_sta.tcl reports: the worst path between two registers,
# and the worst ones out of and into the registers that stand in for the memories. Called by synth.py.
source /proj/flow/synth_sta.tcl
set out {*u_buf.rdata* *u_list.rdata* *u_id_*.rdata*}
set in  {*u_buf.w[*]* *u_buf.r[*]* *u_list.w[*]* *u_list.r[*]* *u_id_*.w[*]* *u_id_*.r[*]*}
puts "path registers"
report_checks -path_delay max -from [all_registers -clock_pins] -to [all_registers -data_pins] -format full -digits 1
puts "path out"
report_checks -path_delay max -from [get_cells $out] -to [all_registers -data_pins] -format full -digits 1
puts "path in"
report_checks -path_delay max -from [all_registers -clock_pins] -to [get_cells $in] -format full -digits 1
