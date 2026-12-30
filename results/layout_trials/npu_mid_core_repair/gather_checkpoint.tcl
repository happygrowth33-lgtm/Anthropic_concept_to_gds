# Save and independently verify the moved layout plus five strengthened drivers.
set reopen [expr {$::env(CHECK_STAGE) eq "recheck"}]
if {$reopen} {
  read_db /work/selected.odb
} else {
  read_db /tmp/input/moved.odb
}
set block [ord::get_db_block]
if {[$block getName] ne "npu_mid_core" || [llength [$block getInsts]]!=74178} {error "database"}
set mods {}
proc verify_placement {role file} {
  global block mods
  set fp [open /tmp/trial/gather/$file r]
  gets $fp header
  set n 0
  while {[gets $fp line]>=0} {
    if {$line eq ""} {continue}
    lassign [split $line "\t"] k x y xx yy orient master extra
    set i [$block findInst $k]
    if {$k in $mods || $i eq "NULL" || [[$i getMaster] getName] ne $master || [$i getOrient] ne $orient || [$i getLocation] ne [list $xx $yy] || [$i isFixed]} {error "bad $role $k"}
    lappend mods $k
    incr n
  }
  close $fp
  return $n
}
if {!$reopen} {
  set ::env(GATHER_DRIVE) boost
  source /tmp/trial/gather_drive.tcl
}
set moved [verify_placement moved gather_moves.tsv]
set sized [verify_placement sized buffers_boost.tsv]
check_placement -verbose
set fixed 0
set guides 0
foreach net [$block getNets] {
  incr guides [llength [$net getGuides]]
  if {![regexp {^by_i\[\d+\]$} [$net getName]]} {continue}
  if {[$net getWire] eq "NULL" || [llength [$net getBTerms]]!=2 || [llength [$net getITerms]]!=0} {error "lost feedthrough"}
  incr fixed
}
if {$moved!=27 || $sized!=5 || $fixed!=2048 || $guides!=0} {error "bad counts"}
set fp [open /work/pins-$reopen.txt w]
foreach k [lsort $mods] {
  set wires {}
  foreach pin [[$block findInst $k] getITerms] {
    set net [$pin getNet]
    lappend wires [list [[$pin getMTerm] getName] [expr {$net eq "NULL" ? "<none>" : [$net getName]}]]
  }
  puts $fp [list $k [lsort $wires]]
}
close $fp
if {!$reopen} {write_db /work/selected.odb}
puts "SAVED_SELECT_CHECK reopen=$reopen moved=$moved sized=$sized fixed=$fixed guides=$guides"
