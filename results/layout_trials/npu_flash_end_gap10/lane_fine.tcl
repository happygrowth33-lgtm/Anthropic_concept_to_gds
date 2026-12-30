# Keep two BUFx4f cells on lane 0 and vary only the drive of the added lane 3 stages.
set extra $::env(STAGES)
foreach cell $extra {
 if {$cell ni {BUFx2_ASAP7_75t_R BUFx3_ASAP7_75t_R BUFx4_ASAP7_75t_R BUFx4f_ASAP7_75t_R}} {error "unplanned cell"}
}
if {[llength $extra]!=$::env(DELAY3)} {error "stage count mismatch"}
set source_file [open /tmp/code/lane_clock.tcl r]
set template [read $source_file]
close $source_file
set hook {    lassign [xy $load] x y}
if {[string first $hook $template]<0} {error "missing insertion point"}
set replacement {    if {$index==3} {set master [lindex $extra [expr {$step-1}]]}
    lassign [xy $load] x y}
eval [string map [list $hook $replacement] $template]
if {[info exists ::env(SAVE_TRIAL)]} {
 write_db /work/lane_clock.odb
 puts "CLOCK_SAVED"
}
