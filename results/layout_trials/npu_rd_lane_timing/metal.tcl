# Two-net experiment on a private copy of the timing1 database.
# Keep the pin access points, every cell and all other routes.
read_db /tmp/input/6_final.odb
set block [ord::get_db_block]
set tech [ord::get_db_tech]
if {[$block getName] ne "npu_rd_lane" || [$block getDbUnitsPerMicron] != 1000} {error "unexpected source"}
proc change_wire {name loads steps} {
  global block tech
  set net [$block findNet $name]
  if {$net eq "NULL" || [$net getWire] eq "NULL"} {error "no wire on $name"}
  set pins {}
  foreach p [$net getITerms] {
    lappend pins "[[$p getInst] getName]/[[$p getMTerm] getName]"
  }
  if {[lsort $pins] ne [lsort $loads] || [llength [$net getBTerms]]} {error "unexpected sinks $name $pins"}
  odb::dbWire_destroy [$net getWire]
  $net clearGuides
  set w [odb::dbWire_create $net]
  set e [odb::dbWireEncoder]
  $e begin $w
  $e newPath [$tech findLayer M1] ROUTED
  set layer 1
  set count 0
  set x -1
  set len 0
  foreach s $steps {
    lassign $s a b
    if {$a eq "via"} {
      if {abs($b-$layer)!=1} {error "non-neighbour via"}
      set type VIA[min_level $layer $b][max_level $layer $b]
      set via [$tech findVia $type]
      if {$via eq "NULL"} {error "missing $type"}
      $e addTechVia $via
      incr count
      set layer $b
    } elseif {$a eq "patch"} {
      if {$layer != 2 || $x != 4401 || $y != 429885} {error "unexpected patch"}
      $e addRect -23 -9 0 9
    } else {
      if {$x != -1} {
        if {$layer % 2 ? $a!=$x : $b!=$y} {error "wrong direction on M$layer"}
        incr len [expr {abs($x-$a)+abs($y-$b)}]
      }
      set x $a
      set y $b
      $e addPoint $x $y
    }
  }
  $e end
  if {$count!=12 || $layer!=1 || [$net getWire] eq "NULL"} {error "incomplete wire $name"}
  puts "REWIRED $name vias=$count nm=$len terminals=$pins"
}
proc min_level {a b} {expr {min($a,$b)}}
proc max_level {a b} {expr {max($a,$b)}}
change_wire net13768 {place13770/A place13771/Y} {
  {5481 330975} {via 2} {4077 330975} {via 3} {4077 331116} {via 4}
  {3948 331116} {via 5} {3948 331280} {via 6} {1360 331280} {via 7}
  {1360 429520} {via 6} {4188 429520} {via 5} {4188 429708} {via 4}
  {4401 429708} {via 3} {4401 429885} {via 2} {patch} {via 1}
}
change_wire {u_dp.r1\[298\]} {{u_dp.buf_wdata\[298\]$_DFFE_PP_/D} _28243_/Y} {
  {3753 673695} {via 2} {3789 673695} {via 3} {3789 674028} {via 4}
  {4044 674028} {via 5} {4044 673872} {via 6} {15248 673872} {via 7}
  {15248 798928} {via 6} {3996 798928} {via 5} {3996 799116} {via 4}
  {3861 799116} {via 3} {3861 799245} {via 2} {3969 799245} {via 1}
}
write_def 6_final.def
write_db 6_final.odb
puts "METAL_SAVED"
define_process_corner -ext_model_index 0 X
set_extraction_rules_file /OpenROAD-flow-scripts/flow/platforms/asap7/rcx_patterns.rules
extract_parasitics
write_spef 6_final.spef
puts "METAL_EXTRACTED"
