# Use one dbWire path per wire segment, patch or via, as in the native detailed router.
# Input commands are read back from the actual two-net DEF by metal_paths.py.
read_db /tmp/stream/6_final.odb
set blk [ord::get_db_block]
set tech [ord::get_db_tech]
if {[$blk getName] ne "npu_rd_lane" || [llength [$blk getInsts]]!=142467 || ![design_is_routed]} {error "invalid layout"}
set nodes {}
foreach n {net13768 {u_dp.r1\[298\]}} {
  set net [$blk findNet $n]
  if {$net eq "NULL" || [llength [$net getITerms]]!=2 || [llength [$net getBTerms]]} {error "net $n"}
  set wire [$net getWire]
  if {$wire eq "NULL"} {error "missing original wire $n"}
  odb::dbWire_destroy $wire
  set w [odb::dbWire_create $net]
  set enc [odb::dbWireEncoder]
  $enc begin $w
  set nv 0
  set nseg 0
  set patches 0
  set f [open /work/paths.tsv r]
  while {[gets $f line]>=0} {
    lassign [split $line "\t"] key m x y op a b c d
    if {$key ne $n} {continue}
    $enc newPath [$tech findLayer $m] ROUTED
    $enc addPoint $x $y
    switch $op {
      wire { $enc addPoint $a $b; incr nseg }
      via {
        set via [$tech findVia $a]
        if {$via eq "NULL"} {error "unknown via $a"}
        $enc addTechVia $via
        incr nv
      }
      patch { $enc addRect $a $b $c $d; incr patches }
      default { error "unknown record $op" }
    }
  }
  close $f
  $enc end
  puts "NATIVE_PATHS $n vias=$nv segments=$nseg patches=$patches"
  if {$nv!=12 || $nseg!=($n eq "net13768"?10:11) || $patches!=($n eq "net13768"?1:0)} {error "record counts"}
  lappend nodes $n
}
if {[llength $nodes]!=2 || ![design_is_routed] || [llength [$blk getInsts]]!=142467} {error "routing state changed"}
check_placement -verbose
write_def /work/6_final.def
write_db /work/6_final.odb
puts "NATIVE_PATHS_SAVED"
