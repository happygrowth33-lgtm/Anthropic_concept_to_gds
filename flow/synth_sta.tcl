# Called by synth_sta.sh with NODE and BLOCK set.
set node $::env(NODE)
set plat /OpenROAD-flow-scripts/flow/platforms/$node
switch $node {
  asap7 {
    set l $plat/lib/NLDM/asap7sc7p5t
    set libs [list {*}[glob ${l}_{AO,OA,SIMPLE}_RVT_TT_nldm_211120.lib.gz] \
      ${l}_INVBUF_RVT_TT_nldm_220122.lib.gz ${l}_SEQ_RVT_TT_nldm_220123.lib]
  }
  gt3  { set libs [glob /proj/flow/platforms/gt3/lib/*.lib] }
  gt2n { set libs [glob $plat/lib/gt2_6t_*_tt_0p7v25c.lib] }
}
foreach f $libs { read_liberty $f }
set r /work/results/$node/$::env(BLOCK)/base/1_synth
read_db $r.odb
read_sdc $r.sdc
report_clock_min_period -include_port_paths
report_checks -path_delay max -format full -digits 1
report_design_area
