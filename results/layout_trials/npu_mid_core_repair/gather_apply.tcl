# Apply site-constrained moves and verify the saved database in a new process.
set reload [expr {$::env(CHECK_STAGE) eq "recheck"}]
if {$reload} {
  read_db /work/moved.odb
} else {
  read_db /tmp/fixed/full.odb
}
set b [ord::get_db_block]
if {[$b getName] ne "npu_mid_core" || [$b getDbUnitsPerMicron]!=1000 || [llength [$b getInsts]]!=74178} {error "input revision"}
set fp [open /tmp/code/gather/gather_moves.tsv r]
gets $fp header
set seen {}
set signals {}
while {[gets $fp line]>=0} {
  if {$line eq ""} {continue}
  lassign [split $line "\t"] name x y x1 y1 o m bit
  set inst [$b findInst $name]
  if {$inst eq "NULL" || [$inst isFixed] || [[$inst getMaster] getName] ne $m || [$inst getOrient] ne $o} {error "wrong cell $name"}
  if {[dict exists $seen $name]} {error "repeated gate $name"}
  dict set seen $name 1
  if {!$reload} {
    if {[$inst getLocation] ne [list $x $y]} {error "input location $name"}
    $inst setLocation $x1 $y1
  }
  if {[$inst getLocation] ne [list $x1 $y1]} {error "location mismatch $name"}
  foreach pin [$inst getITerms] {
    set net [$pin getNet]
    if {$net ne "NULL" && [$net getSigType] eq "SIGNAL"} {dict set signals [$net getName] $net}
  }
}
close $fp
if {[dict size $seen]==0} {error "no moves"}
check_placement -verbose
set fixed 0
foreach net [$b getNets] {
  if {![regexp {^by_i\[\d+\]$} [$net getName]]} {continue}
  if {[$net getWire] eq "NULL" || [llength [$net getBTerms]]!=2 || [llength [$net getITerms]]!=0} {error "lost feedthrough"}
  incr fixed
}
if {$fixed!=2048} {error "feedthrough count"}
set length 0
dict for {name n} $signals {
  set xs {};set ys {}
  foreach pin [$n getITerms] {
    lassign [$pin getAvgXY] ok x y
    if {!$ok} {error "pin $name"}
    lappend xs $x
    lappend ys $y
  }
  foreach t [$n getBTerms] {
    set rect [$t getBBox]
    lappend xs [expr {([$rect xMin]+[$rect xMax])/2}]
    lappend ys [expr {([$rect yMin]+[$rect yMax])/2}]
  }
  incr length [expr {[tcl::mathfunc::max {*}$xs]-[tcl::mathfunc::min {*}$xs]+[tcl::mathfunc::max {*}$ys]-[tcl::mathfunc::min {*}$ys]}]
}
if {!$reload} {write_db /work/moved.odb}
puts "GATHER_LEGAL reload=$reload cells=[dict size $seen] nets=[dict size $signals] hpwl_nm=$length fixed=$fixed"
