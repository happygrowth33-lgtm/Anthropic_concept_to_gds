# Re-open signal guides in an independent process. No edits to the baseline run.
source /tmp/diag/libraries.tcl
read_db /tmp/out/guide.odb
read_sdc /tmp/out/guide.sdc
source /OpenROAD-flow-scripts/flow/platforms/asap7/setRC.tcl
set db [ord::get_db_block]
if {[$db getName] ne "npu_act_seg"} {error "unexpected top"}
set n 0;set targets {}
foreach inst [$db getInsts] {
    if {![regexp {^act_boost_[0-9]+$} [$inst getName]]} {continue}
    incr n
    if {[[$inst getMaster] getName] ne "BUFx6f_ASAP7_75t_R" || [$inst getPlacementStatus] ne "PLACED"} {error "unplaced ECO instance"}
    foreach pin {A Y} {
        set net [[$inst findITerm $pin] getNet]
        if {$net eq "NULL" || [$net getSigType] ne "SIGNAL" || [llength [$net getITerms]]!=2 || [$net getWire] ne "NULL" || ![llength [$net getGuides]]} {error "invalid topology on [$inst getName]/$pin"}
        dict set targets [$net getName] $net
    }
}
if {$n!=2763 || [dict size $targets]!=5526} {error "incomplete buffer change"}
puts "REOPENED [dict size $targets] SIGNALS $n BUFFERS"
check_placement -placeable -verbose
set_routing_layers -signal M2-M7 -clock M2-M7
detailed_route -output_drc /tmp/out/eco_drc.rpt -output_maze /tmp/out/eco_maze.log -verbose 1 -drc_report_iter_step 5
set errors [detailed_route_num_drvs]
set missing 0
dict for {name net} $targets {if {[$net getWire] eq "NULL"} {incr missing}}
puts "DETAILED_RESULT errors=$errors missing=$missing"
write_db /tmp/out/5_2_route.odb
write_sdc -no_timestamp /tmp/out/5_2_route.sdc
if {$errors!=0 || $missing!=0} {error "route not clean"}
puts "DETAILED_CLEAN"
