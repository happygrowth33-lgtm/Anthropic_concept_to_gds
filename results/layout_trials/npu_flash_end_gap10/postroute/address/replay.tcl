# A scratch database with the R2 cells and terminal shapes kept in place.
read_db /tmp/baseline/6_final.odb
set blk [ord::get_db_block]
set tech [ord::get_db_tech]
if {[$blk getName] ne "npu_rd_lane" || [$blk getDbUnitsPerMicron]!=1000 || [llength [$blk getInsts]]!=142467 || ![design_is_routed]} {error "unexpected R2 input"}
set fp [open /tmp/input/paths.tsv r]
while {[gets $fp line]>=0} {
    set p [split $line "\t"]
    lappend items([lindex $p 0]) [lrange $p 1 end]
}
close $fp
set expected(net25178) {pb_253/A wire25180/Y}
set expected(net18464) {wire18466/A wire18467/Y}
if {[lsort [array names items]] ne [lsort [array names expected]]} {error "incorrect edit set"}
foreach n [lsort [array names items]] {
    set net [$blk findNet $n]
    if {$net eq "NULL" || [$net getWire] eq "NULL" || [llength [$net getBTerms]]} {error "wrong net $n"}
    set pins {}
    foreach t [$net getITerms] {lappend pins "[[$t getInst] getName]/[[$t getMTerm] getName]"}
    if {[lsort $pins] ne [lsort $expected($n)]} {error "$n pins $pins"}
    odb::dbWire_destroy [$net getWire]
    $net clearGuides
    set w [odb::dbWire_create $net]
    set enc [odb::dbWireEncoder]
    $enc begin $w
    foreach record $items($n) {
        lassign $record m x y op a b c d
        $enc newPath [$tech findLayer $m] ROUTED
        $enc addPoint $x $y
        switch $op {
            wire {$enc addPoint $a $b}
            via {
                set via [$tech findVia $a]
                if {$via eq "NULL"} {error "via $a"}
                $enc addTechVia $via
            }
            patch {$enc addRect $a $b $c $d}
            default {error "bad command $record"}
        }
    }
    $enc end
    puts "ECO_ROUTE $n $pins [llength $items($n)]"
}
if {![design_is_routed] || [llength [$blk getInsts]]!=142467} {error "routing or instance count changed"}
check_placement -verbose
write_def /work/6_final.def
write_db /work/6_final.odb
puts "PLACED_AND_ROUTED 142467"
