# Use the isolated strip placement database. No database is written.
read_db /work/results/asap7/npu_strip/base/4_cts.odb
set block [ord::get_db_block]
set tags 0
set tiles 0
set ties 0
set loose 0
set count 0
set missing 0
foreach inst [$block getInsts] {
  set master [$inst getMaster]
  set name [$master getName]
  set box [$inst getBBox]
  if {[$inst getPlacementStatus] in {UNPLACED NONE}} {incr missing}
  if {[string match TIE* $name]} {incr ties}
  if {![$master isBlock]} {incr loose; continue}
  incr count
  puts "MACRO $name [$inst getName] [$box xMin] [$box yMin] [$box xMax] [$box yMax] [$inst getOrient]"
  if {$name ne "mac_tile_fp4_core"} {continue}
  incr tiles
  set seen {}
  foreach pin [$inst getITerms] {
    set n [[$pin getMTerm] getName]
    if {![regexp {^(seg_tag|y_tag)\[([0-9]+)\]$} $n -> bus bit]} {continue}
    if {$bit >= 5} {error "unexpected $n"}
    dict set seen $n 1
    if {$bus ne "seg_tag"} {continue}
    set net [$pin getNet]
    if {$net eq "NULL" || [llength [$net getITerms]] != 2} {error "missing driver $n"}
    foreach peer [$net getITerms] {
      if {$peer eq $pin} {continue}
      if {[[$peer getMTerm] getIoType] ne "OUTPUT"} {error "no output driving $n"}
      incr tags
      puts "TAG [$inst getName] $n [[$peer getInst] getName] [[$peer getMTerm] getName]"
    }
  }
  if {[dict size $seen] != 10} {error "incorrect tag interface"}
}
puts "COUNTS macros $count tiles $tiles driven_tag_inputs $tags ties $ties loose $loose unplaced $missing"
if {$count != 15 || $tiles != 2 || $tags != 10 || $loose || $ties || $missing} {error "strip topology failed"}
check_placement -placeable -verbose
puts "PLACEMENT_OK"
