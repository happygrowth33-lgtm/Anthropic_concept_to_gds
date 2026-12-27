# tclsh flow/test_strap_more.tcl
# Compare the interval search with every possible lower edge on a small grid.
source [file join [file dirname [info script]] strap_more.tcl]
proc check_gap {busy floor most want} {
  set found [strap_gap $busy 10 30 $floor $most $want 6 2]
  set best ""
  for {set y $floor} {$y <= $most} {incr y} {
    set clear 1
    foreach box $busy {
      lassign $box left bottom right top
      if {$left < 32 && $right > 8 && $bottom < $y + 8 && $top > $y - 2} {
        set clear 0
        break
      }
    }
    if {$clear && ($best eq "" || abs($want - $y) < abs($want - $best))} { set best $y }
  }
  if {$found ne $best} { error "found '$found', expected '$best' at target $want with obstacles $busy" }
}

# Exact clearances, overlapping obstacles, no space and a corridor one position wide.
check_gap {} 20 19 19
check_gap {{4 12 8 40} {32 12 36 40}} 0 50 24
check_gap {{10 0 15 20} {20 30 35 52}} 0 50 23
check_gap {{12 15 14 27} {15 2 17 20} {18 22 24 53}} 0 50 10
expr {srand(303)}
for {set trial 0} {$trial < 1000} {incr trial} {
  set busy {}
  for {set i 0} {$i < $trial % 12} {incr i} {
    set x [expr {int(rand() * 36)}]
    set y [expr {int(rand() * 70) - 10}]
    lappend busy [list $x $y [expr {$x + 4}] [expr {$y + 1 + int(rand() * 16)}]]
  }
  check_gap $busy 0 50 [expr {int(rand() * 60) - 5}]
}
puts "1,004 strap gap checks passed"
