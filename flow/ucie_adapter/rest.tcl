# clock power of the flip-flops when nothing moves: all data still, clock running, no clock gates in this netlist
set plat /OpenROAD-flow-scripts/flow/platforms/asap7
set l $plat/lib/NLDM/asap7sc7p5t
foreach f [list {*}[glob ${l}_{AO,OA,SIMPLE}_RVT_TT_nldm_211120.lib.gz] ${l}_INVBUF_RVT_TT_nldm_220122.lib.gz ${l}_SEQ_RVT_TT_nldm_220123.lib] { read_liberty $f }
set r /work/results/asap7/ucie_adapter/base/1_synth
read_db $r.odb
read_sdc $r.sdc
set_power_activity -global -activity 0
set_power_activity -input -activity 0
puts "== all, data still"
report_power
foreach p {u_tx.s_d* u_tx.s_* u_rx.pl_data*} {
  set c [get_cells $p]
  puts "== $p: [llength $c] cells"
}
puts "== header stage"
report_power -instances [get_cells {u_tx.s_d*}] -digits 4 > a.txt
set f [open a.txt]; set n 0; while {[gets $f line] >= 0} { if {$n < 6} {puts $line}; incr n }; close $f; puts "$n lines"
exit
