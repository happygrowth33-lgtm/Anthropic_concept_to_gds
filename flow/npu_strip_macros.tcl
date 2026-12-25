# The blocks of npu_strip stand exactly where npu_strip_place.txt says. The command place_macro would move a block until its pins meet the tracks of
# the strip; here the wires follow the pins, and a mirrored block has its tracks half a pitch beside those of its neighbour.
rename place_macro place_macro_on_tracks
proc place_macro {args} {
  array set a $args; set i [[ord::get_db_block] findInst $a(-macro_name)]
  $i setOrient $a(-orientation); $i setLocation {*}[lmap v $a(-location) {expr {round($v * 1000)}}]; $i setPlacementStatus FIRM
  set b [$i getBBox]; puts "npu_strip: $a(-macro_name) $a(-orientation) [$b xMin] [$b yMin] [$b xMax] [$b yMax]"
}
source /proj/flow/hbf_wr_cores_macros.tcl
