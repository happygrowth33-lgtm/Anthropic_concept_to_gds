# Diagnostic fixed wires. Inputs include the two selected 12f drivers.
read_db /tmp/resized.odb
set db [ord::get_db_block]
set tech [ord::get_db_tech]
set m5 [$tech findLayer M5]
set via56 [$tech findVia VIA56]
set via67 [$tech findVia VIA67]
if {[$db getName] ne "npu_flash_end" || $via56 eq "NULL" || $via67 eq "NULL"} {error "unexpected technology or design"}
set routes [open /work/routes.tsv r]
gets $routes header
set count 0
set cuts 0
while {[gets $routes line]>=0} {
    lassign [split $line "\t"] name x u c lo hi style
    set n [$db findNet $name]
    if {$n eq "NULL" || [$n getWire] ne "NULL" || [llength [$n getITerms]]!=2 || [llength [$n getBTerms]]} {error "net $name"}
    foreach t [$n getITerms] {
        set cell [[[$t getInst] getMaster] getName]
        lassign [$t getAvgXY] ok px py
        if {!$ok || !(($cell eq "npu_rd_lane" && $py==1098966 && $px==$x) || ($cell eq "npu_link_host" && $py==1109034 && $px==$u))} {error "terminal $name"}
    }
    set e [odb::dbWireEncoder]
    $e begin [odb::dbWire_create $n]
    $e newPath $m5 FIXED
    $e addPoint $x 1098966
    if {$lo!=0} {
        if {$lo%64!=16} {error "M6 track $lo"}
        $e addPoint $x $lo
        $e addTechVia $via56
        if {$c!=0} {
            if {$c%64==16} {
                set jump $via67
            } elseif {$c%48==12} {
                set jump $via56
            } else {error "off track"}
            if {$hi%64!=16 || $hi<=$lo || abs($x-$c)<96 || abs($u-$c)<96} {error "intermediate $name"}
            $e addPoint $c $lo
            $e addTechVia $jump
            $e addPoint $c $hi
            $e addTechVia $jump
            $e addPoint $u $hi
            incr cuts 2
        } else {
            if {abs($u-$x)<96} {error "spacing $name"}
            $e addPoint $u $lo
        }
        $e addTechVia $via56
        incr cuts 2
    } elseif {$u!=$x} {error "misaligned $name"}
    $e addPoint $u 1109034
    $e end
    incr count
}
close $routes
if {$count!=3007 || $cuts!=7708} {error "counts $count $cuts"}
write_db /work/short.odb
puts "LINK_WIRED signals=$count cuts=$cuts"
