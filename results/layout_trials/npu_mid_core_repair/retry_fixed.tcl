# Diagnostic global-route replay only. No timing repair or admission into judged.
set plat /OpenROAD-flow-scripts/flow/platforms/asap7
set lib $plat/lib/NLDM/asap7sc7p5t
source $plat/liberty_suppressions.tcl
foreach f [list {*}[glob ${lib}_{AO,OA,SIMPLE}_RVT_TT_nldm_211120.lib.gz] \
    ${lib}_INVBUF_RVT_TT_nldm_220122.lib.gz ${lib}_SEQ_RVT_TT_nldm_220123.lib] {read_liberty $f}
foreach run $::env(CHILDREN) {
  set b [lindex [split [string map {_asap7_ /} $run] /] 0]
  read_liberty /tmp/runs/$run/results/asap7/$b/base/${b}_typ.lib
}
set home /tmp/runs/$::env(INPUT_RUN)/results/asap7/npu_mid_core/base
read_db /tmp/fixed/full.odb
read_sdc $home/4_cts.sdc
source $plat/setRC.tcl
set block [ord::get_db_block]
set die [$block getDieArea]
if {[$block getName] ne "npu_mid_core" || [$die xMax]!=641952 || [$die yMax]!=134784} {error "unexpected floorplan"}
check_placement -verbose
set pins [open /tmp/results/terminals.tsv w]
puts $pins "port\tlayer\tx1\ty1\tx2\ty2\tnet"
set guides 0
set count 0
foreach net [$block getNets] {incr guides [llength [$net getGuides]]}
if {$guides!=0} {error "stale routing guides in CTS input"}
foreach term [$block getBTerms] {
    if {[$term getSigType] in {POWER GROUND}} {continue}
    foreach p [$term getBPins] {foreach s [$p getBoxes] {
      puts $pins "[$term getName]\t[[$s getTechLayer] getName]\t[$s xMin]\t[$s yMin]\t[$s xMax]\t[$s yMax]\t[[$term getNet] getName]"
      incr count
    }}
}
close $pins
set m [open /tmp/results/macros.tsv w]
puts $m "macro\tname\tx1\ty1\tx2\ty2"
foreach i [$block getInsts] {
  if {![$i isBlock]} {continue}
  set bb [$i getBBox]
  puts $m "[[$i getMaster] getName]\t[$i getName]\t[$bb xMin]\t[$bb yMin]\t[$bb xMax]\t[$bb yMax]"
}
close $m
puts "MID_INPUT instances=[llength [$block getInsts]] guides=$guides pins=$count"
set ::env(MIN_ROUTING_LAYER) M2
set ::env(MAX_ROUTING_LAYER) M7
set ::env(MIN_CLK_ROUTING_LAYER) M4
set ::env(ROUTING_LAYER_ADJUSTMENT) 0.25
source $plat/fastroute.tcl
puts "MID_PIN_ACCESS [clock seconds]"
pin_access
set second_router [expr {[info exists ::env(MID_CUGR)] && $::env(MID_CUGR) eq "1"}]
if {$second_router} {
    # Preserve the unscaled state and pin accesses independently of routing.
    write_db /tmp/results/access.odb
    foreach layer [[ord::get_db_tech] getLayers] {
        set a [$layer getLayerAdjustment]
        if {$a!=0} {set_global_routing_layer_adjustment [$layer getName] [expr {$a*0.4}]}
    }
    puts "MID_SECOND_ROUTER adjustment=0.10 layers=M2-M7 iterations=10"
}
set keep {};set ordinary 0
foreach net [$block getNets] {
    if {[$net getSigType] in {POWER GROUND}} {continue}
    if {[regexp {^by_i\[\d+\]$} [$net getName]]} {
        if {[$net getWire] eq "NULL" || [llength [$net getBTerms]]!=2 || [llength [$net getITerms]]} {error "bad bypass net"}
        lappend keep $net
    } elseif {[llength [$net getITerms]]+[llength [$net getBTerms]]>=2} {
        grt::add_net_to_route $net
        incr ordinary
    }
}
if {[llength $keep]!=2048 || $ordinary<70000} {error "target count"}
puts "MID_ROUTE [clock seconds] fixed=[llength $keep] other=$ordinary"
# Both runs keep signals on M2 through M7. These are diagnostic guides.
if {$second_router} {
    global_route -use_cugr -congestion_report_file /tmp/results/congestion.rpt \
        -congestion_iterations 10 -congestion_report_iter_step 5 -allow_congestion -verbose
} else {
    global_route -congestion_report_file /tmp/results/congestion.rpt \
        -congestion_iterations 5 -congestion_report_iter_step 5 -allow_congestion -verbose
}
foreach net $keep {
    if {[$net getWire] eq "NULL" || [llength [$net getGuides]]} {error "rerouted a fixed feedthrough"}
}
write_guides /tmp/results/trial.guide
if {$second_router} {
    set lacking 0
    foreach net [$block getNets] {
        if {[$net getSigType] in {POWER GROUND} || [regexp {^by_i\[\d+\]$} [$net getName]]} {continue}
        if {[llength [$net getITerms]]+[llength [$net getBTerms]]>=2 && ![llength [$net getGuides]]} {incr lacking}
    }
    puts "MID_CUGR_STATUS missing=$lacking congested=[has_congestion]"
    set room_kib 0
    if {![catch {exec df -Pk /tmp/results} sizes]} {
        set room_kib [lindex [regexp -all -inline {\S+} [lindex [split $sizes "\n"] 1]] 3]
    }
    if {[string is integer -strict $room_kib] && $room_kib>675840} {
        write_db /tmp/results/trial.odb
    }
}
puts "MID_MEASURED [clock seconds]"
