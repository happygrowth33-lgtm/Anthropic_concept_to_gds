# Omit only the upstream global-router guides from a throwaway copy.
# They do not describe the resolved signal routes. Check the serialized DEF before use.
read_db /tmp/stream/6_final.odb
set b [ord::get_db_block]
if {[$b getName] ne "npu_rd_lane" || [llength [$b getInsts]] != 142467 || ![design_is_routed]} {error "unexpected input"}
set n 0
foreach net [$b getNets] {
  set count [llength [$net getGuides]]
  if {$count == 0} {continue}
  incr n $count
  $net clearGuides
  if {[llength [$net getGuides]]} {error "stale guides"}
}
puts "CLEARED_GUIDES $n"
if {$n != 483233} {error "unexpected set of global guides"}
if {![design_is_routed] || [llength [$b getInsts]]!=142467} {error "route state changed"}
write_db /work/6_final.odb
write_def /work/6_final.def
puts "STRIPPED_DB_WRITTEN"
