# Where the cells of some groups stand on a stage: STAGE, WHAT (patterns of instance names); median and extent in um. PATHS: the cells of so many of the worst paths, LIM: slack below which they count, TO: pattern of their ends
source $::env(SCRIPTS_DIR)/load.tcl
load_stage_input $::env(STAGE)
set block [ord::get_db_block]; set u [$block getDbUnitsPerMicron]
proc mid {i} { set b [$i getBBox]; return [list [expr {([$b xMin]+[$b xMax])/2.0/$::u}] [expr {([$b yMin]+[$b yMax])/2.0/$::u}]] }
foreach pat $::env(WHAT) {
  set xs {}; set ys {}
  foreach i [$block getInsts] { if {[string match $pat [string map {\\ {}} [$i getName]]]} { lassign [mid $i] x y; lappend xs $x; lappend ys $y } }
  if {![llength $xs]} { puts "RESULT $pat: none"; continue }
  set xs [lsort -real $xs]; set ys [lsort -real $ys]; set n [llength $xs]
  puts "RESULT [format {%-34s} $pat] n [format %5d $n]  x [format {%6.1f %6.1f %6.1f} [lindex $xs 0] [lindex $xs [expr {$n/2}]] [lindex $xs end]]  y [format {%6.1f %6.1f %6.1f} [lindex $ys 0] [lindex $ys [expr {$n/2}]] [lindex $ys end]]"
}
if {[info exists ::env(PATHS)]} {
  estimate_parasitics -placement
  set seen 0; set to [expr {[info exists ::env(TO)] ? $::env(TO) : "*"}]
  foreach p [find_timing_paths -path_delay max -group_path_count 4000 -endpoint_path_count 1 -slack_max [expr {[info exists ::env(LIM)] ? $::env(LIM) : 0}]] {
    if {![string match $to [string map {\\ {}} [get_full_name [get_property $p endpoint]]]]} continue
    if {[incr seen] > $::env(PATHS)} break
    puts "RESULT path [get_property $p slack] [get_full_name [get_property $p startpoint]] -> [get_full_name [get_property $p endpoint]]"
    set last ""
    foreach pt [get_property $p points] {
      set pin [get_property $pt pin]; set n [regsub {/[^/]*$} [get_full_name $pin] ""]; if {$n eq $last} continue; set last $n
      set i [$block findInst $n]; if {$i eq "NULL"} continue
      lassign [mid $i] x y; puts "RESULT    [format {%7.1f %7.1f} $x $y]  [format %7.1f [expr {[get_property $pt arrival]}]] $n [[$i getMaster] getName]"
    }
  }
}
exit
