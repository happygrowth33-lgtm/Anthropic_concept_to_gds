# For blocks that only carry wires over a distance (attn_turn, attn_trunk, attn_spine): every cell stands where /proj/flow/<block>_cells.txt says,
# nothing is left for the placer and the clock tree tool, which would weigh what is not to be weighed here: all bits of a bus on parallel ways, all
# branches of a clock equally long. PRE_GLOBAL_PLACE_TCL of the block; lines of the file (um, left lower corner of a cell):
#   cell <name> <master> <x> <y> <from>      a new clock repeater; from: another cell, port:<input>, or net:<output> = what drives the last cell before it
#   back <output> <step> <step> ...          from an output back to where its signal comes from; a step is
#        L,<x>,<y>         a BUFx12f stands here in front of the output: the last cell if that is a buffer, else a new one behind it
#        R,<x>,<y>         a new repeater here
#        F,<x>,<y>,<cell>  the register that comes next stands here (with the inverter behind it), its clock comes from this cell
#        J,<cell>          comes from this cell
#   rest <x> <y> <cell>                      every cell that is left, side by side, and the clock of those that have one
set ::np_block [ord::get_db_block]; set ::np_buf BUFx12f_ASAP7_75t_R; set ::np_k 0; set ::np_l 0; array unset ::np_out; array unset ::np_done
proc np_at {i x y} {
  $i setLocation [expr {540 + int(round(($x - 0.54) / 0.054)) * 54}] [expr {540 + int(round(($y - 0.54) / 0.27)) * 270}]; $i setPlacementStatus PLACED
  set ::np_done([$i getName]) 1
}
proc np_new {name master x y net type} {                 ;# a new cell driven by net; its output net
  set i [odb::dbInst_create $::np_block [[ord::get_db] findMaster $master] $name]; np_at $i $x $y
  set o [odb::dbNet_create $::np_block ${name}_n]; $o setSigType $type; [$i findITerm A] connect $net; [$i findITerm Y] connect $o
  return $o
}
proc np_in {i} { foreach t [$i getITerms] { if {[$t isInputSignal] && [[$t getMTerm] getName] in {A D}} { return $t } }; error "[$i getName]: no input" }
proc np_driver {net} { set t [$net getFirstOutput]; return [expr {$t eq "NULL" ? "NULL" : [$t getInst]}] }
proc np_leaf {port} { return [np_driver [[$::np_block findBTerm $port] getNet]] }
proc np_behind {i port x y} {                            ;# the last cell is no buffer (the inverter of a register): it keeps its work, the buffer comes between it and the output
  set out [[$::np_block findBTerm $port] getNet]; set t [$out getFirstOutput]; $t disconnect
  set b [odb::dbInst_create $::np_block [[ord::get_db] findMaster $::np_buf] np_l[incr ::np_l]]; np_at $b $x $y
  set n [odb::dbNet_create $::np_block np_l${::np_l}_n]; $n setSigType SIGNAL; $t connect $n; [$b findITerm A] connect $n; [$b findITerm Y] connect $out
  return [$b findITerm A]
}
proc np_tick {i cell} { foreach t [$i getITerms] { if {[[$t getMTerm] getName] eq "CLK"} { $t disconnect; $t connect $::np_out($cell) } } }
set f [open /proj/flow/$::env(DESIGN_NAME)_cells.txt]; set np_lines [split [read $f] "\n"]; close $f; set np_rest {}
foreach l $np_lines {
  switch [lindex $l 0] {
    cell {
      lassign $l - name master x y from
      set net [switch -glob $from { port:* { [$::np_block findBTerm [string range $from 5 end]] getNet } net:* { [np_in [np_leaf [string range $from 4 end]]] getNet } default { set ::np_out($from) } }]
      set ::np_out($name) [np_new np_$name ${master}_ASAP7_75t_R $x $y $net CLOCK]
    }
    back {
      set port [lindex $l 1]; set to NULL                ;# the input that the next step leads to
      foreach s [lrange $l 2 end] {
        lassign [split $s ,] what x y ck
        switch $what {
          L {
            set i [np_leaf $port]; set m [[$i getMaster] getName]
            if {[string match BUF* $m]} { $i swapMaster [[ord::get_db] findMaster $::np_buf]; set to [np_in $i] }
            if {[string match TIE* $m] || $to ne "NULL"} { np_at $i $x $y } else { set to [np_behind $i $port $x $y] }
          }
          R { set net [$to getNet]; $to disconnect; $to connect [np_new np_r[incr ::np_k] $::np_buf $x $y $net SIGNAL]; set to [[$::np_block findInst np_r$::np_k] findITerm A] }
          J { $to disconnect; $to connect $::np_out($x) }
          F {
            set i [np_driver [$to getNet]]; set dx 1.458
            while {![string match DFF* [[$i getMaster] getName]]} { np_at $i [expr {$x + $dx}] $y; set dx [expr {$dx + 0.5}]; set i [np_driver [[np_in $i] getNet]] }
            np_at $i $x $y; np_tick $i $ck; set to [np_in $i]
          }
        }
      }
    }
    rest { set np_rest [lrange $l 1 3] }
  }
}
set np_n 0
foreach i [$::np_block getInsts] {
  if {[$i isFixed] || [info exists ::np_done([$i getName])]} { continue }
  if {![llength $np_rest]} { error "npu_plan: no place for [$i getName], a [[$i getMaster] getName]" }
  lassign $np_rest x y ck; np_at $i [expr {$x + 2.16 * ($np_n % 4)}] [expr {$y + 0.27 * ($np_n / 4)}]; np_tick $i $ck; incr np_n
}
puts "npu_plan: [array size ::np_done] cells placed, $::np_k of them new repeaters, $::np_l new buffers behind an inverter, [array size ::np_out] of the clock; $np_n without a place of their own"
global_connect
proc global_placement {args} { puts "all cells are placed by npu_plan.tcl" }
