set c TT; set l /OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/asap7sc7p5t; set b $::env(B)
foreach f [concat [glob ${l}_{AO,OA,SIMPLE}_RVT_${c}_nldm_211120.lib.gz] [glob ${l}_INVBUF_RVT_${c}_nldm_220122.lib.gz]] { read_liberty $f }
read_db $b/6_final.odb; read_sdc $b/6_final.sdc; read_spef $b/6_final.spef
set x [with_output_to_variable y {report_check_types -max_slew -violators -digits 1}]
set dbu [expr {double([[ord::get_db_tech] getDbUnitsPerMicron])}]; set blk [ord::get_db_block]; array set by {}
foreach line [split $y \n] {
  if {![string match *VIOLATED* $line]} continue
  lassign $line pin limit slew
  set k [string last / $pin]; set it [[$blk findInst [string range $pin 0 $k-1]] findITerm [string range $pin $k+1 end]]
  set net [$it getNet]; set d [$net getFirstOutput]; set who [expr {$d eq "NULL" ? "PORT" : [[[$d getInst] getMaster] getName]}]
  set w 0; set wire [$net getWire]; if {$wire ne "NULL"} { set w [expr {[$wire getLength] / $dbu}] }
  set fan [llength [$net getITerms]]
  lappend by($who) [list $slew [format %.0f $w] $fan [$net getName]]
}
foreach w [array names by] { set s [lsort -real -decreasing -index 0 $by($w)]; puts "DRIVER $w: [llength $s]; slew, um, pins, net: [lrange $s 0 5]" }
exit
