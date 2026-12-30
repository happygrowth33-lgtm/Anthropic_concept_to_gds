# Read the existing CTS checkpoint without altering it. Include signal nets touching a swiglu_lane.
read_db $::env(trial_odb)
set db [ord::get_db_block]
set nets {}
proc clean {v} {return [string map {\\ {}} $v]}
puts "UNITS [$db getDbUnitsPerMicron]"
foreach i [$db getInsts] {
 set m [$i getMaster]
 if {![string match swiglu_lane [$m getName]]} continue
 set name [clean [$i getName]]
 set rect [$i getBBox]
 if {[$i getOrient] ne "R0"} {error "unexpected orientation"}
 puts "LANE $name [$m getName] [$rect xMin] [$rect yMin] [$rect xMax] [$rect yMax] [$i getOrient]"
 foreach it [$i getITerms] {
  set n [$it getNet]
  if {$n eq "NULL" || [$n getSigType] ne "SIGNAL"} continue
  dict set nets [$n getName] $n
 }
}
dict for {nn n} $nets {
 set pins {}
 set xs {};set ys {}
 foreach it [$n getITerms] {
   set inst [$it getInst]
   lassign [$it getAvgXY] ok x y
   if {!$ok} {error "no coordinate on $nn"}
   if {[string match swiglu_lane [[$inst getMaster] getName]]} {
    lappend pins [clean [$inst getName]] [[$it getMTerm] getName] $x $y
   } else {lappend xs $x; lappend ys $y}
 }
 foreach t [$n getBTerms] {
  set box [$t getBBox]
  lappend xs [expr {([$box xMin]+[$box xMax])/2}];lappend ys [expr {([$box yMin]+[$box yMax])/2}]
 }
 set bounds {}
 if {[llength $xs]} {set bounds [list [tcl::mathfunc::min {*}$xs] [tcl::mathfunc::min {*}$ys] [tcl::mathfunc::max {*}$xs] [tcl::mathfunc::max {*}$ys]]}
 puts "NET [clean $nn]|$bounds|[join $pins { }]"
}
puts "COUNT [dict size $nets]"
set f [open /tmp/out/cells.tsv w]
foreach i [$db getInsts] {
 if {[$i isBlock]} {continue}
 set b [$i getBBox]
 if {[$b xMax]<254000 || [$b yMax]<44000} {continue}
 puts $f "[$b xMin]\t[$b yMin]\t[$b xMax]\t[$b yMax]\t[$i isFixed]"
}
close $f
