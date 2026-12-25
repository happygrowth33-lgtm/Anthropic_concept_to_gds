# Global placement of a core whose free room is bands and narrow channels between macros (room_place.py has the method and the reason).
# PRE_GLOBAL_PLACE_TCL of <block>.mk: puts itself in the place of the command global_placement. Settings (both may be left out):
#   ROOM_WINDOWS   file with lines "<y0> <y1> <regular expression>": registers that shall stand between these heights (um), for the timing
#   ROOM_DENSITY   how full the rows may get in bands, in channels, in pieces for one repeater (below 2.5 um), with the repeaters that are still to
#                  come (room_place.py counts them at the places where they will be wanted): 0.75,0.7,0.5
# Needs GPL_TIMING_DRIVEN = 0. Nets of clocks do not pull; a clock gate goes to the middle of its registers (it is copied and spread later).
# In the file, sizes and places in database units: U units per um | R row x0 x1 y0 y1 | C cell w h name x y master | N net, driver first: number of the
# cell or x:y:<master of the macro or port>/<pin> | G clock gate and the cells behind it
proc room_dump {file} {
  set block [ord::get_db_block]; set f [open $file w]; set n 0; set ::room_cells {}
  puts $f "U [$block getDbUnitsPerMicron]"
  foreach r [$block getRows] { set b [$r getBBox]; puts $f "R [$b xMin] [$b xMax] [$b yMin] [$b yMax]" }
  foreach i [$block getInsts] {
    if {[$i isBlock] || [$i isFixed]} { continue }
    set m [$i getMaster]; set num([$i getId]) $n; lappend ::room_cells $i; incr n
    puts $f "C [$m getWidth] [$m getHeight] [string map {\\ {} { } _} [$i getName]] [join [$i getLocation]] [$m getName]"
  }
  foreach net [$block getNets] {
    if {[$net getSigType] in {POWER GROUND}} { continue }
    set pins {}; set driver {}; set gate 0
    foreach t [$net getITerms] {
      set i [$t getInst]; set out [$t isOutputSignal]
      if {[info exists num([$i getId])]} {
        set p $num([$i getId]); if {$out && [string match ICG* [[$i getMaster] getName]]} { set gate 1 }
      } else { set b [$t getBBox]; set p [expr {([$b xMin] + [$b xMax]) / 2}]:[expr {([$b yMin] + [$b yMax]) / 2}]:[[$i getMaster] getName]/[string map {\\ {}} [[$t getMTerm] getName]] }
      if {$out} { set driver $p } else { lappend pins $p }
    }
    foreach t [$net getBTerms] {
      set b [$t getBBox]; set p [expr {([$b xMin] + [$b xMax]) / 2}]:[expr {([$b yMin] + [$b yMax]) / 2}]:port/[string map {\\ {}} [$t getName]]
      if {[$t getIoType] eq "INPUT"} { set driver $p } else { lappend pins $p }
      if {[$t getName] eq "clk"} { set driver {} ; break }
    }
    if {!$gate && [$net getSigType] eq "CLOCK"} { continue }                                    ;# but the nets of copied gates count
    if {$driver ne "" && [llength $pins]} { puts $f "[expr {$gate ? {G} : {N}}] $driver [join $pins]" }
  }
  close $f
}
proc room_load {file} {
  set f [open $file]; set k 0
  while {[gets $f line] >= 0} { set i [lindex $::room_cells $k]; $i setLocation [lindex $line 0] [lindex $line 1]; $i setPlacementStatus PLACED; incr k }
  close $f; puts "room_place: $k cells placed"
}
if {![llength [info commands room_global_placement]]} {
  rename global_placement room_global_placement
  proc global_placement {args} {
    set d $::env(OBJECTS_DIR)/room; file mkdir $d; room_dump $d/net.txt
    puts [exec /opt/orfs-python/bin/python3 /proj/flow/room_place.py $d/net.txt $d/place.txt [expr {[info exists ::env(ROOM_DENSITY)] ? $::env(ROOM_DENSITY) : "0.75,0.7,0.5"}] \
      {*}[expr {[info exists ::env(ROOM_WINDOWS)] ? $::env(ROOM_WINDOWS) : {}}] 2>@1]
    room_load $d/place.txt
  }
}
