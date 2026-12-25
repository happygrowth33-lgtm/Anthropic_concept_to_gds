# Buffers in front of the output pins whose driver stands far away. repair_design looks at the edges at cells only: a pin of the block at the end of a long wire
# gets a slow edge without any message, also with set_max_transition on the port (hbf_rd_core, load 30 fF, behind repair_design: 433 of 2,739 outputs slower than
# 100 ps, the worst 2,570 ps). With a cell at the pin the wire gets its repeaters like every other one. To be called before repair_design.
#   port_buffers <um> <master>   for the outputs whose driver is farther away than this;   port_edges <ps>   counts the outputs with slower edges
proc port_buffers {{far 40} {master BUFx8_ASAP7_75t_R}} {
  set block [ord::get_db_block]; set u [$block getDbUnitsPerMicron]; set cell [[ord::get_db] findMaster $master]; set core [$block getCoreArea]; set k 0
  foreach port [$block getBTerms] {
    if {[$port getIoType] ne "OUTPUT" || [set net [$port getNet]] eq "NULL" || [set from [$net getFirstOutput]] eq "NULL"} { continue }
    set b [[lindex [$port getBPins] 0] getBBox]; set x [expr {([$b xMin] + [$b xMax]) / 2}]; set y [expr {([$b yMin] + [$b yMax]) / 2}]; set d [$from getBBox]
    if {abs(([$d xMin] + [$d xMax]) / 2 - $x) + abs(([$d yMin] + [$d yMax]) / 2 - $y) < $far * $u} { continue }
    set new [odb::dbNet_create $block pb_n$k]; foreach t [$net getITerms] { $t disconnect; $t connect $new }          ;# the port keeps its net and its name
    set i [odb::dbInst_create $block $cell pb_$k]; [$i findITerm A] connect $new; [$i findITerm Y] connect $net; incr k
    set x [expr {max([$core xMin], min($x, [$core xMax] - [$cell getWidth]))}]; set y [expr {max([$core yMin], min($y, [$core yMax] - [$cell getHeight]))}]
    $i setLocation [expr {$x / 54 * 54}] [expr {$y / 270 * 270}]; $i setPlacementStatus PLACED
  }
  global_connect; puts "port_buffers: $k outputs are farther than $far um from their driver"; return $k
}
proc port_edges {{limit 100}} {
  set n 0; set worst 0; set who {}
  foreach p [all_outputs] { foreach e {slew_max_rise slew_max_fall} { set v [get_property $p $e]; if {[string is double -strict $v]} { if {$v > $worst} { set worst $v; set who [get_full_name $p] }; if {$v > $limit} { incr n; break } } } }
  puts "port_edges: $n of [llength [all_outputs]] outputs slower than $limit ps, the slowest [format %.0f $worst] ps ($who)"; return $n
}
