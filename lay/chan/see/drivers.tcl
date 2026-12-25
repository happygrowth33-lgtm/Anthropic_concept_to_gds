# Ports whose net has no driver (or only another port), and nets with several drivers
read_db /in/results/asap7/$::env(BLOCK)/base/$::env(STEP).odb; set bl [ord::get_db_block]
foreach b [$bl getBTerms] {
  set n [$b getNet]; if {$n eq "NULL"} { puts "PORT [$b getName] [$b getIoType]: no net"; continue }
  if {[$n getSigType] in {POWER GROUND}} { continue }
  set d 0; foreach i [$n getITerms] { if {[$i isOutputSignal]} { incr d } }; set others 0; foreach o [$n getBTerms] { if {[$o getName] ne [$b getName]} { incr others } }
  if {[$b getIoType] eq "OUTPUT" && $d != 1} { puts "PORT [$b getName] [$b getIoType]: net [$n getName], $d drivers, $others other ports" }
  if {[$b getIoType] eq "INPUT" && [$n getITermCount] == 0} { puts "PORT [$b getName] [$b getIoType]: nobody reads it" }
}
exit
