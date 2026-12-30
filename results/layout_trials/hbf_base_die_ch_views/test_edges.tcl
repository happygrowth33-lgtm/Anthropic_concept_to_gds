# Provisional views for a parent floorplan. Never use as extracted signoff.
set block $::env(BLOCK)
set stage $::env(CHECKPOINT)
set plat /OpenROAD-flow-scripts/flow/platforms/asap7
set lib $plat/lib/NLDM/asap7sc7p5t
source $plat/liberty_suppressions.tcl
foreach f [list {*}[glob ${lib}_{AO,OA,SIMPLE}_RVT_TT_nldm_211120.lib.gz] \
    ${lib}_INVBUF_RVT_TT_nldm_220122.lib.gz ${lib}_SEQ_RVT_TT_nldm_220123.lib] {read_liberty $f}
foreach f [glob /tmp/rams/*_TT.lib] {read_liberty $f}
foreach name $::env(CHILD_RUNS) {
    set m [lindex [split $name /] 0]
    set m [string range $m 0 [expr {[string first _asap7_ $m] - 1}]]
    read_liberty /tmp/runs/$name/results/asap7/$m/base/${m}_typ.lib
}
set root /tmp/runs/$::env(RUN_NAME)/results/asap7/$block/base
# 4_cts.sdc includes propagated clk and the original io latency.
if {$stage ne "4_cts"} { error "use the same CTS snapshot for both trials" }
if {$::env(TEST_CASE) eq "before"} {
  read_db $root/$stage.odb
} else {
  read_db /tmp/trial_db/$stage.odb
}
read_sdc $root/$stage.sdc
set b [ord::get_db_block]
if {[$b getName] ne $block} {error "unexpected database"}
if {$block eq "hbf_rd_core"} {
    source /tmp/runs/$::env(RUN_NAME)/src/flow/long_wires_rc.tcl
    puts "EDGE_RC long_wires_rc"
} else {
    source $plat/setRC.tcl
    puts "EDGE_RC setRC"
}
estimate_parasitics -placement
set side [get_ports fw_data*]
if {[llength $side]!=1024} {error "unexpected fw_data width"}
set pin_end [expr {$block eq "hbf_dat" ? "-to" : "-from"}]
puts "EDGE_INPUT $block $::env(TEST_CASE) [llength [$b getInsts]] [llength $side] $pin_end"
foreach scope {block bus} {
    set flags {}
    if {$scope eq "bus"} {set flags [list $pin_end $side]}
    foreach sense {max min} {
        puts "EDGE $scope $sense"
        report_checks {*}$flags -path_delay $sense -sort_by_slack -group_path_count 1 -digits 4
    }
}
puts "EDGE_DONE $block $::env(TEST_CASE)"
