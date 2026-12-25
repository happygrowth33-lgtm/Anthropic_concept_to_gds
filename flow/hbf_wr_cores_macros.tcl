# Macros of a level-2 core: /proj/flow/<block>_place.txt has lines "<instance, * and ? allowed> <x> <y> <orientation>", um from the lower
# left corner of the core. Every macro must match exactly one line and every line one macro.
set f [open /proj/flow/$::env(DESIGN_NAME)_place.txt]; set lines [split [read $f] "\n"]; close $f
set rows {}
foreach l $lines { set w [regexp -all -inline {\S+} [regsub {#.*} $l ""]]; if {[llength $w] == 4} { lappend rows $w } }
set seen {}
foreach m [find_macros] {
  set n [string map {\\ {}} [$m getName]]; set hit {}
  foreach r $rows { if {[string match [lindex $r 0] $n]} { lappend hit $r } }
  if {[llength $hit] != 1} { error "macro $n: [llength $hit] lines" }
  lassign [lindex $hit 0] p x y o; lappend seen $p
  place_macro -macro_name [$m getName] -orientation $o -location [list $x $y]
}
if {[llength [lsort -unique $seen]] != [llength $rows]} { error "[llength $rows] lines, [llength [lsort -unique $seen]] of them used" }
