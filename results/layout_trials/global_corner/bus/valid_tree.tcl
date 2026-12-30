# Traverse the physical buffer trees of all four f_v inputs.
# Stop at the first logic pin on each branch, including all 16 SRAM write enables.
read_db $::env(EDGE_DB)
set db [ord::get_db_block]
if {[$db getName] ne "npu_edge_a"} {error "wrong block"}
set h [open $::env(VALID_TSV) w]
puts $h "lane\tdepth\tnet\tdriver\tloads\tlength_nm\tguides\tsink\tpin\tmodel\tkind\tx\ty"
set seen {}
set memory {}
set nbuf 0
set other 0
for {set lane 0} {$lane<4} {incr lane} {
    set root [format {f_v[%d]} $lane]
    set pending [list [list 0 $root [[$db findBTerm $root] getNet]]]
    while {[llength $pending]} {
        lassign [lindex $pending 0] depth driver net
        set pending [lrange $pending 1 end]
        set name [$net getName]
        if {[dict exists $seen $name]} {error "unexpected merge $name"}
        dict set seen $name 1
        set length 0
        set num 0
        foreach g [$net getGuides] {
            incr num
            if {[$g getLayer] ne [$g getViaLayer]} {continue}
            set b [$g getBox]
            set x2 [expr {min(641820,[$b xMax])}]
            set y2 [expr {min(139650,[$b yMax])}]
            incr length [expr {$x2-[$b xMin]+$y2-[$b yMin]-2*570}]
        }
        set loads {}
        foreach it [$net getITerms] {
            if {[[$it getMTerm] getIoType] eq "INPUT"} {lappend loads $it}
        }
        if {![llength $loads]} {error "no loads at $name"}
        foreach it $loads {
            set inst [$it getInst]
            set sink [$inst getName]
            set model [[$inst getMaster] getName]
            set pin [[$it getMTerm] getName]
            lassign [$it getAvgXY] ok x y
            if {!$ok} {error "missing location $sink"}
            if {[regexp {^BUFx[0-9]+f?_ASAP7_75t_R$} $model] && $pin eq "A"} {
                set kind buffer
                incr nbuf
                lappend pending [list [expr {$depth+1}] $sink [[$inst findITerm Y] getNet]]
            } elseif {[$inst isBlock]} {
                if {$model ne "ram2p_64x128" || $pin ne "we" || [dict exists $memory $sink]} {error "memory pin $sink"}
                dict set memory $sink $lane
                set kind memory
            } else {
                incr other
                set kind logic
            }
            puts $h [join [list $lane $depth $name $driver [llength $loads] $length $num $sink $pin $model $kind $x $y] "\t"]
        }
    }
}
close $h
if {[dict size $memory]!=16} {error "missing write enables"}
puts "VALID_TREE [dict size $seen] $nbuf [dict size $memory] $other"
