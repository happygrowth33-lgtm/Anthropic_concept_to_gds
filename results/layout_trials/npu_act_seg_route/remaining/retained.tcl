# Count the wires and vias carried into the detailed router. Read-only.
read_db $::env(ACT_INPUT)
set block [ord::get_db_block]
if {[$block getName] ne "npu_act_seg"} {error "wrong input"}
set target {}
set buffers 0
foreach i [$block getInsts] {
    if {![regexp {^act_boost_[0-9]+$} [$i getName]]} continue
    incr buffers
    foreach p {A Y} {dict set target [[[$i findITerm $p] getNet] getName] 1}
}
set counts {}
set decoder [odb::new_dbWireDecoder]
set end $::odb::dbWireDecoder_END_DECODE
set tv $::odb::dbWireDecoder_TECH_VIA
set via $::odb::dbWireDecoder_VIA
set matched 0
foreach net [$block getNets] {
    set type [$net getSigType]
    if {$type ni {SIGNAL CLOCK}} continue
    set name [$net getName]
    set w [$net getWire]
    set g [llength [$net getGuides]]
    if {[dict exists $target $name]} {
        if {$w ne "NULL" || $g==0} {error "edited net $name"}
        set group edited
        incr matched
    } elseif {$w eq "NULL"} {set group other_unwired} else {set group retained}
    dict incr counts $group.nets
    dict incr counts $group.guides $g
    if {$g>0} {dict incr counts $group.guided_nets}
    if {$w eq "NULL"} continue
    $decoder begin $w
    set n 0
    while {[set op [$decoder next]]!=$end} {
        if {$op==$tv || $op==$via} {incr n}
    }
    dict incr counts $group.vias $n
}
if {$matched!=[dict size $target]} {error "unaccounted target"}
puts "CENSUS buffers $buffers target_nets $matched $counts"
