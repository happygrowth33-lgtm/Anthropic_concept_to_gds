# Does read_sdc take the constraints the way the flow reads them after the synthesis? OLD: the version that stopped trial t6, has to fail here too.
foreach m $::env(MACROS) { read_liberty /macros/$m/views/${m}_TT.lib }
set l /OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/asap7sc7p5t
foreach f [list {*}[glob ${l}_{AO,OA,SIMPLE}_RVT_TT_nldm_211120.lib.gz] ${l}_INVBUF_RVT_TT_nldm_220122.lib.gz ${l}_SEQ_RVT_TT_nldm_220123.lib] { read_liberty $f }
read_db /in/results/asap7/hbf_base_die_ch/base/2_1_floorplan.odb
array set ::env {DESIGN_NAME hbf_base_die_ch CLK_PS 1000 IO_LATENCY 1850}; unset -nocomplain ::env(CORNER)
foreach {name file} {OLD /out/t6_old.sdc NEW /flow/hbf_base_die_ch.sdc} {
  if {$name eq "NEW" || [file exists $file]} { puts "SDC $name: [expr {[catch { read_sdc $file } text] ? "STOPPED: [string range $text 0 160]" : "read, [llength [all_clocks]] clocks"}]" }
}
foreach p {u_link/rst_n u_channel.u_dat/rst_n} { puts "== $p"; report_checks -to [get_pins $p] -path_delay max -format full -digits 1 }
