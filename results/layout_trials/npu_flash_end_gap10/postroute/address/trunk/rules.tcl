# Same postroute database and child models. Recover the independent common-pin test.
set fh [open /proj/flow/signoff.tcl r]
set original [read $fh]
close $fh
set cut [string first {say registers} $original]
set start [string first {# The rule for every block:} $original]
set last [string first {# Edges at our output pins} $original $start]
if {$cut<1 || $start<=$cut || $last<=$start} {error "signoff checkpoints changed"}
eval [string range $original 0 [expr {$cut-1}]]
if {$corner ne "TT" || $block ne "npu_flash_end" || $check_ps!=1000} {error "incorrect configuration"}
puts "SLEW_DETAILS_START"
report_check_types -max_slew -violators -digits 3
puts "SLEW_DETAILS_END"
eval [string range $original $start [expr {$last-1}]]
puts "COMMON_TT_DONE $corner"
