# Straps of M5 that end flush with a strap of M6: 12 nm longer. pdngen lets a strap of M5 end with the last rail of its supply. If the last M6
# strap of that supply reaches beyond this rail, pdngen lengthens M5 to the edge of M6 and no further: the vias between the two stand at the very
# end of their metal, where the kit wants 11 nm more (V5.M5.EN.1). Found by the rule check in hbf_mgt (54 places) and npu_disp (2 places).
# Three uses: before the routing (pdn_post.tcl, every new layout), in a finished layout (step "ends" of all.sh), and alone, to count the places:
#   ODB=<database> openroad -exit -no_init -no_splash strap_ends.tcl
proc strap_ends {{put 1}} {
  set block [ord::get_db_block]; set u [$block getDbUnitsPerMicron]; set more [expr {int(0.012 * $u)}]; set piece [expr {int(0.024 * $u)}]; set n 0
  foreach net [$block getNets] {
    if {[lsearch {POWER GROUND} [$net getSigType]] < 0} { continue }
    foreach wire [$net getSWires] {
      set m5 {}; set m6 {}
      foreach b [$wire getWires] {
        if {[$b isVia]} { continue }
        switch [[$b getTechLayer] getName] { M5 { lappend m5 [list [$b xMin] [$b yMin] [$b xMax] [$b yMax] [$b getWireShapeType]]; set layer [$b getTechLayer] } M6 { lappend m6 [list [$b xMin] [$b yMin] [$b xMax] [$b yMax]] } }
      }
      set m5 [lsort -unique $m5]
      foreach a $m5 {
        lassign $a x0 y0 x1 y1 type; set top $y1; set low $y0
        foreach b $m5 { lassign $b s0 t0 s1 t1; if {$s0 == $x0 && $s1 == $x1 && $t0 <= $y1 && $t1 >= $y0} { set top [expr {max($top, $t1)}]; set low [expr {min($low, $t0)}] } }      ;# with the pieces that touch it
        foreach c [lsort -unique $m6] {
          lassign $c u0 v0 u1 v1
          if {$u0 > $x0 || $u1 < $x1} { continue }                       ;# this M6 does not cross the strap
          if {$v1 <= $y1 && $top - $v1 < $more && $v0 >= $y0} { incr n; if {$put} { odb::dbSBox_create $wire $layer $x0 [expr {$y1 - $piece}] $x1 [expr {$v1 + $more}] $type } }
          if {$v0 >= $y0 && $v0 - $low < $more && $v1 <= $y1} { incr n; if {$put} { odb::dbSBox_create $wire $layer $x0 [expr {$v0 - $more}] $x1 [expr {$y0 + $piece}] $type } }
        }
      }
    }
  }
  return $n
}
if {[info exists ::env(ODB)]} { read_db $::env(ODB); puts "strap_ends: [strap_ends 0] straps of M5 end less than 12 nm behind a strap of M6" }
if {[info exists ::env(ENDS)]} {                                           ;# all.sh: from the finished layout to where the flow makes its last files
  set r /work/results/$::env(NODE)/$::env(BLOCK)/base; read_db $r/6_final.odb
  unset ::env(ENDS); set ::env(AFTER_PDN_TCL) ""; source /proj/flow/pdn_post.tcl      ;# both repairs of the grid, the pieces of M4 too: attn_turn was routed without that step (V3.M4.AUX.2 at 23,569 crossings)
  puts "ENDS [strap_ends 0] straps of M5 too short are left"
  write_db $r/5_2_route.odb; file copy -force $r/6_final.sdc $r/5_2_route.sdc
}
