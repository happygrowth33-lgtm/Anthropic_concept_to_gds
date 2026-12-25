# Clock gates: registers behind each and how far they stand apart
foreach st $::env(STAGES) {
  set db [odb::dbDatabase_create]; odb::read_db $db /work/results/asap7/$::env(BLOCK)/base/$st.odb; set block [[$db getChip] getBlock]
  foreach i [$block getInsts] {
    if {![string match ICG* [[$i getMaster] getName]]} { continue }
    set n [[$i findITerm GCLK] getNet]; if {$n eq "NULL"} { continue }
    set xs {}; set ys {}; foreach t [$n getITerms] { if {[$t isInputSignal]} { lassign [[$t getInst] getLocation] x y; lappend xs $x; lappend ys $y } }
    if {![llength $xs]} { continue }
    set xs [lsort -integer $xs]; set ys [lsort -integer $ys]; lassign [$i getLocation] gx gy
    puts "GATE $st [string map {\\ {}} [$i getName]] [[$i getMaster] getName] [llength $xs] [expr {([lindex $xs end] - [lindex $xs 0]) / 1000}] [expr {([lindex $ys end] - [lindex $ys 0]) / 1000}] [expr {abs($gx - ([lindex $xs 0] + [lindex $xs end]) / 2) / 1000}] [expr {abs($gy - ([lindex $ys 0] + [lindex $ys end]) / 2) / 1000}]"
  }
}
exit
