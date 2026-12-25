# Power of the routed decoder at 1 GHz, typical corner, with the change rate of every net from simulation (power_layout.py).
# A net has its own name in the simulation or, where Yosys kept another one, that of a cell pin on it (<cell>.<pin>). Nets behind buffers and
# inverters, which the simulation does not have, get the rate of the net in front, clock gates' outputs too: they rest while the gate is shut.
set plat /OpenROAD-flow-scripts/flow/platforms/asap7
set l $plat/lib/NLDM/asap7sc7p5t
foreach f [list {*}[glob ${l}_{AO,OA,SIMPLE}_RVT_TT_nldm_211120.lib.gz] ${l}_INVBUF_RVT_TT_nldm_220122.lib.gz ${l}_SEQ_RVT_TT_nldm_220123.lib] { read_liberty $f }
set r /work/results/asap7/hbf_ecc_dec/base/$::env(STAGE)
read_db $r.odb
set ::env(DESIGN_NAME) hbf_ecc_dec; set ::env(CLK_PS) 1000; set ::env(IO_LATENCY) 0
source /proj/flow/constraint.sdc
set_propagated_clock [get_clocks clk]
if {[file exists $r.spef]} { read_spef $r.spef } else { source $plat/setRC.tcl; estimate_parasitics -placement }
proc report {name} { puts "POWER $name"; report_power -digits 5 }
# the way of the sign-off: every input new and random in every cycle, the tool spreads it through the logic
set_power_activity -input -activity 0.5 -duty 0.5
set_power_activity -input_ports [get_ports rst_n] -activity 0 -duty 1
report signoff

# every signal net: its driver, the names it can have in the simulation, and the net in front if the driver is a buffer (1) or inverter (-1)
set nets {}
foreach net [[ord::get_db_block] getNets] {
  if {[$net getSigType] in {POWER GROUND}} continue
  set n [$net getName]
  set d [$net getFirstOutput]; if {$d eq "NULL"} continue
  set inst [$d getInst]; set master [[$inst getMaster] getName]
  set pin($n) [get_pins [$inst getName]/[[$d getMTerm] getName]]
  set names($n) [list [string map {\\ {} / .} $n]]
  foreach it [$net getITerms] { lappend names($n) [string map {\\ {} / .} [[$it getInst] getName].[[$it getMTerm] getName]] }
  set front($n) {}
  if {[regexp {^(BUF|HB|CKINVDC|INV)x?} $master -> kind]} {
    foreach it [$inst getITerms] { if {[$it isInputSignal] && [$it getNet] ne "NULL"} { set front($n) [list [[$it getNet] getName] [expr {$kind in {BUF HB} ? 1 : -1}]] } }
  }
  lappend nets $n
}
# change rate and share of time at 1, {} if nobody knows
proc rate {n} {
  global known act names front
  if {[info exists known($n)]} { return $known($n) }
  set known($n) {}
  if {![info exists names($n)]} { set c [string map {\\ {} / .} $n]; if {[info exists act($c)]} { set known($n) $act($c) }; return $known($n) }
  foreach c $names($n) { if {[info exists act($c)]} { set known($n) $act($c); return $known($n) } }
  if {[llength $front($n)]} {
    lassign $front($n) m sign; set x [rate $m]
    if {[llength $x]} { lassign $x a d; set known($n) [list $a [expr {$sign > 0 ? $d : 1 - $d}]] }
  }
  return $known($n)
}
foreach f [lsort [glob /act/*.txt]] {
  array unset act; array unset known
  set h [open $f]; while {[gets $h line] >= 0} { lassign $line n a d; set act([string map {/ .} $n]) [list $a $d] }; close $h
  set found 0; set lost {}
  foreach p [all_inputs -no_clocks] { set n [string map {\\ {}} [get_property $p full_name]]; if {[info exists act($n)]} { lassign $act($n) a d; set_power_activity -input_ports $p -activity $a -duty $d } }
  foreach n $nets { set x [rate $n]; if {[llength $x]} { set_power_activity -pins $pin($n) -activity [lindex $x 0] -duty [lindex $x 1]; incr found } else { lappend lost $n } }
  puts "ACTIVITY [file rootname [file tail $f]] nets $found known, [llength $lost] left to the tool: [lrange $lost 0 5]"
  report [file rootname [file tail $f]]
}
exit
