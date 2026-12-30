# Isolated hold-repair experiment only. Source at the end of npu_spine_clock.tcl
# while rebuilding the spine from its placed checkpoint. Both synchronizer
# flops share the same asynchronous reset net. Preserve reset polarity.
set rst_input [[$::cp_block findBTerm rst_n] getNet]
set rst_loads [$rst_input getITerms]
if {[llength $rst_loads] != 2 || [llength [$rst_input getBTerms]] != 1} {
    error "unexpected reset fanout"
}
foreach pin $rst_loads {
    if {[[$pin getMTerm] getName] ne "RESETN" || ![$pin isInputSignal]} {
        error "the reset sink is not a reset pin"
    }
}
set rst_wire $rst_input
for {set h 0} {$h < 3} {incr h} {
    set rst_wire [cp_buf HB4xp67_ASAP7_75t_R $rst_wire 2.97 [expr {$::sp_root + 0.27 * ($h - 1)}] rst_delay_$h]
    $rst_wire setSigType SIGNAL
}
foreach pin $rst_loads {
    $pin disconnect
    $pin connect $rst_wire
}
if {[llength [$rst_input getITerms]] != 1 || [llength [$rst_wire getITerms]] != 3} {
    error "reset reconnection failed"
}
puts "RESET_TRIAL 3 non-inverting HB4 cells drive both RESETN pins"
