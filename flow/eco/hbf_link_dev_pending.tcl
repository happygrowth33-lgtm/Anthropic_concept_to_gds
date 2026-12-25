# hbf_link_rx.sv, register "pending": takes pl_valid and fv out of its cone in a database that was placed with the old line
#   pending <= pl_valid || fv || late || ...        (md5 fb45e7cc)        ->        pending <= late || ...        (md5 37ed890f)
# Needed only for a database made from the old RTL: a run that starts with today's RTL has the repair from the synthesis on.
#   openroad -exit pending_eco.tcl      with IN and OUT in the environment (4_cts.odb, any stage before the routing will do); then check_placement must be clean
# In front of the register stands a tree of ANDs of inverted signals. Every input pin that comes from pl_valid or fv is moved to the net of another
# input of the same AND: a & a = a, no new cell, nothing moves, the clock tree stays. Any other kind of gate: stop, nothing is written.
read_db $::env(IN); set block [ord::get_db_block]
proc plain {n} { string map {\\ {}} $n }
proc source_of {net} {                                      ;# through buffers and inverters back to a gate, a register or a port
  while 1 {
    set o [$net getFirstOutput]; if {$o eq "NULL"} { return [plain [$net getName]] }
    set i [$o getInst]; if {![regexp {^(BUF|INV|HB|CKINV)} [[$i getMaster] getName]]} { return [plain [$i getName]] }
    foreach t [$i getITerms] { if {[$t isInputSignal]} { set net [$t getNet] } }
  }
}
proc is_out {s} { expr {$s eq "pl_valid" || [string match {u_rx.fv$_*} $s]} }
foreach i [$block getInsts] { if {[string match {u_rx.pending$_*} [plain [$i getName]]] && [string match DFF* [[$i getMaster] getName]]} { set reg $i } }
foreach t [$reg getITerms] { if {[[$t getMTerm] getName] eq "D"} { set todo [list [$t getNet]] } }; array set seen {}; set pins {}
while {[llength $todo]} {                                   ;# the whole cone, back to registers and ports
  set net [lindex $todo end]; set todo [lrange $todo 0 end-1]; if {[info exists seen([$net getName])]} continue
  set seen([$net getName]) 1; set o [$net getFirstOutput]; if {$o eq "NULL"} continue
  set i [$o getInst]; set m [[$i getMaster] getName]; if {[regexp {^(DFF|DLL|ICG|ram2p)} $m]} continue
  foreach t [$i getITerms] {
    if {![$t isInputSignal]} continue
    if {![regexp {^(BUF|INV|HB|CKINV)} $m] && [is_out [source_of [$t getNet]]]} { lappend pins $t } else { lappend todo [$t getNet] }
  }
}
puts "pins of pl_valid and fv in the cone: [llength $pins]"; if {![llength $pins]} { puts "nothing to do"; exit 0 }
foreach t $pins {
  set g [$t getInst]; set m [[$g getMaster] getName]; if {![string match AND* $m]} { puts "STOP: [$g getName] is a $m, no AND"; exit 1 }
  set keep {}; foreach u [$g getITerms] { if {[$u isInputSignal] && ![is_out [source_of [$u getNet]]]} { set keep [$u getNet] } }
  if {$keep eq {}} { puts "STOP: nothing else enters [$g getName]"; exit 1 }
  puts "$m [$g getName] pin [[$t getMTerm] getName]: [[$t getNet] getName] ([source_of [$t getNet]]) -> [$keep getName]"; set net [$t getNet]; $t disconnect; $t connect $keep
  while {[llength [$net getITerms]] == 1 && [llength [$net getBTerms]] == 0} {      ;# what now drives nothing goes, back to the first net with other loads
    set i [[$net getFirstOutput] getInst]; if {![regexp {^(BUF|INV|HB|CKINV)} [[$i getMaster] getName]]} break
    foreach u [$i getITerms] { if {[$u isInputSignal]} { set back [$u getNet] } }
    puts "removed: [[$i getMaster] getName] [$i getName]"; odb::dbInst_destroy $i; odb::dbNet_destroy $net; set net $back
  }
}
check_placement -verbose
write_db $::env(OUT); puts "written: [llength [$block getInsts]] cells"
exit
