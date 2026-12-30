# rst_n only clears registers at once: their release comes two cycles later as data out of the registers at the pin
# (hbf_rd_core.sv, rs_sync), so the moment of its rising edge does not matter anywhere.
set_false_path -from [get_ports rst_n]
# ORFS uses TC before clock synthesis. Keep the job's IO_LATENCY until the
# pre-CTS script applies CS_PINS. Signoff uses the measured pin latencies.
if {$io_latency > 0 && [info exists ::env(CORNER)] && $::env(CORNER) in {TT SS FF}} {
  set_clock_latency [expr {850 * [dict get {TT 1.0 SS 1.36 FF 0.77} $::env(CORNER)]}] [get_clocks io]
}
