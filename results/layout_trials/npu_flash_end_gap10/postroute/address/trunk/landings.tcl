# Only two M1 rectangles are added. Rebuild the two nets from the unchanged DEF primitives.
read_db /tmp/base/6_final.odb
set blk [ord::get_db_block]
set tech [ord::get_db_tech]
if {[$blk getName] ne "npu_flash_end" || [llength [$blk getInsts]]!=358662 || ![design_is_routed]} {error "incorrect input"}
set fh [open /tmp/landings.tsv]
while {[gets $fh line]>=0} {
    set parts [split $line "\t"]
    lappend records([lindex $parts 0]) [lrange $parts 1 end]
}
close $fh
if {[lsort [array names records]] ne "net3232 net3976"} {error "wrong nets"}
foreach key {net3232 net3976} name {hold3233 hold3977} x {435501 441765} y {1101645 1105695} {
    set inst [$blk findInst $name]
    set net [$blk findNet $key]
    if {[[$inst getMaster] getName] ne "HB2xp67_ASAP7_75t_R" || [[$inst findITerm Y] getNet] ne $net} {error "bad source"}
    if {[$net getWire] eq "NULL" || [llength [$net getITerms]]!=2 || [llength [$net getBTerms]]} {error "bad wiring"}
    odb::dbWire_destroy [$net getWire]
    set enc [odb::dbWireEncoder]
    $enc begin [odb::dbWire_create $net]
    set found 0
    foreach record $records($key) {
        lassign $record m u v op a b c d
        $enc newPath [$tech findLayer $m] ROUTED
        if {$op eq "wire"} {
            if {$c eq ""} {$enc addPoint $u $v} else {$enc addPoint $u $v $c}
            if {$d eq ""} {$enc addPoint $a $b} else {$enc addPoint $a $b $d}
        } elseif {$op eq "via"} {
            $enc addPoint $u $v
            $enc addTechVia [$tech findVia $a]
            if {$m eq "M1" && $a eq "VIA12" && $u==$x && $v==$y} {incr found}
        } elseif {$op eq "patch"} {
            $enc addPoint $u $v
            $enc addRect $a $b $c $d
        } else {error "bad operation $record"}
    }
    if {$found!=1} {error "missing pin via"}
    # Local Y starts at x=202 and the via centre lies at x=207 nm.
    # Extend its 18 nm high horizontal M1 finger 4 nm left to the via edge at 198.
    $enc newPath [$tech findLayer M1] ROUTED
    $enc addPoint $x $y
    $enc addRect -9 -18 9 0
    $enc end
    puts "LANDING $key $name $x $y"
}
if {![design_is_routed]} {error "unrouted"}
write_def /work/landings.def
set_routing_layers -signal M2-M7 -clock M2-M7
drt::check_drc -box {431000 1099000 444000 1108000} -marker_name lane2 -output_file /work/landings.drc
puts "CHECKED_LANDINGS [file size /work/landings.drc]"
