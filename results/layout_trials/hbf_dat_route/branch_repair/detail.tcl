# One isolated trial. The parent mounts the original SDC, new database and
# measured TSV read-only. /work must be a separate empty result directory.
if {[file exists /work/5_2_route.odb] || [file exists /work/5_route_drc.rpt]} {
    error "refusing to replace an existing detailed route"
}
set plat /OpenROAD-flow-scripts/flow/platforms/asap7
source $plat/liberty_suppressions.tcl
set libs [lsort [glob /tmp/libs/*.blib]]
if {[llength $libs] != 24} {error "wrong library set"}
foreach lib $libs {read_liberty $lib}
read_db /tmp/local/drive/drive.odb
read_sdc /tmp/db/5_1_grt.sdc
source $plat/setRC.tcl
set_propagated_clock [all_clocks]
set top [ord::get_db_block]
if {[$top getName] ne "hbf_dat" || [llength [$top getInsts]]!=100099 ||
    [llength [$top getNets]]!=94743 || [llength [$top getBTerms]]!=4423} {error "wrong address trial database"}
set expected {}
foreach input {/tmp/reference/physical/trial.tsv /tmp/local/physical/trial.tsv} {
set f [open $input]
gets $f header
while {[gets $f line]>=0} {
    set values [split $line "\t"]
    if {[llength $values]!=9} {error "bad guide record"}
    dict lappend expected [lindex $values 0] [lrange $values 1 end]
}
close $f
}
set records 0
set terminals 0
dict for {key planned} $expected {
    set n [$top findNet $key]
    if {$n eq "NULL" || [$n getSigType] ne "SIGNAL" || [$n getWire] ne "NULL"} {error "bad signal $key"}
    set got {}
    foreach g [$n getGuides] {
        set box [$g getBox]
        lappend got [list [[$g getLayer] getName] [[$g getViaLayer] getName] [$g isConnectedToTerm] [$g isCongested] [$box xMin] [$box yMin] [$box xMax] [$box yMax]]
    }
    if {[lsort $got] ne [lsort $planned]} {error "unexpected guides for $key"}
    incr records [llength $got]
    set pins [llength [lsearch -all -index 2 -exact $got 1]]
    set local [expr {$key eq "_013284_" && [llength $got]==2 && $pins==1 &&
                     [llength [lsearch -all -index 1 -exact $got M1]]==1}]
    if {$pins+$local!=[llength [$n getITerms]]} {error "unexpected terminals for $key"}
    incr terminals $pins
}
if {[dict size $expected]!=85 || $terminals!=179 || $records!=1652} {error "missing routes"}
set bad [check_placement -placeable -verbose]
if {$bad ne "" && $bad ne "0"} {error "invalid placement $bad"}
set_routing_layers -signal M2-M7 -clock M2-M7
puts "HBF_DETAIL_INPUT [dict size $expected] $terminals $records"
if {![info exists ::env(RUN_TRIAL_DRT)] || $::env(RUN_TRIAL_DRT) ne "1"} {exit 0}
detailed_route -output_drc /work/5_route_drc.rpt -output_maze /work/maze.log -droute_end_iter 64 -verbose 1 -drc_report_iter_step 5
set violations [detailed_route_num_drvs]
set missing 0
foreach key [dict keys $expected] {
    if {[[$top findNet $key] getWire] eq "NULL"} {incr missing}
}
set routed [design_is_routed]
puts "HBF_DETAIL_RESULT violations=$violations missing=$missing routed=$routed"
write_db /work/5_2_route.odb
write_sdc -no_timestamp /work/5_2_route.sdc
if {$violations || $missing || !$routed} {error "inspect detailed route"}
check_antennas -report_file /work/drt_antennas.log
puts "HBF_DETAIL_ROUTED"
