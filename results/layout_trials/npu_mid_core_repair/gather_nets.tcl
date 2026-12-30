read_db /tmp/fixed/full.odb
set b [ord::get_db_block]
if {[$b getName] ne "npu_mid_core" || [$b getDbUnitsPerMicron]!=1000} {error "input"}
proc clean {name} {return [string map {\\ {}} $name]}
set gates {}
foreach net [$b getNets] {
  if {![regexp {^u_gather\.u_act\.y_data\[([0-9]+)\]$} [clean [$net getName]] -> bit]} {continue}
  foreach pin [$net getITerms] {
    if {[[$pin getMTerm] getIoType] ne "OUTPUT"} {continue}
    set cell [$pin getInst]
    if {![string match AO21x* [[$cell getMaster] getName]] || [$cell isFixed] || [dict exists $gates $bit]} {error "driver mismatch $bit"}
    dict set gates $bit $cell
  }
}
if {[dict size $gates] != 1856} {error "expected 1856 drivers"}
set nets {}
set out [open /work/drivers.tsv w]
for {set bit 0} {$bit<1856} {incr bit} {
  set cell [dict get $gates $bit]
  puts $out "$bit\t[$cell getName]"
  foreach pin [$cell getITerms] {
    set n [$pin getNet]
    if {$n eq "NULL" || [$n getSigType] ne "SIGNAL"} {continue}
    dict set nets [clean [$n getName]] $n
  }
}
close $out
set out [open /work/fanout.tsv w]
set total 0
dict for {name net} $nets {
  foreach pin [$net getITerms] {
    set m [$pin getMTerm]
    lassign [$pin getAvgXY] ok x y
    if {!$ok} {error "no pin $name"}
    puts $out "$name\t[[$pin getInst] getName]\t[$m getName]\t[$m getIoType]\t$x\t$y"
    incr total
  }
  foreach pin [$net getBTerms] {
    set r [$pin getBBox]
    puts $out "$name\tPORT\t[clean [$pin getName]]\t[$pin getIoType]\t[expr {([$r xMin]+[$r xMax])/2}]\t[expr {([$r yMin]+[$r yMax])/2}]"
    incr total
  }
}
close $out
puts "GATHER_FANOUT [dict size $gates] [dict size $nets] $total"
