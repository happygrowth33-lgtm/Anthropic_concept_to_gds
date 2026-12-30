# Trace the 2048 one-to-one input paths from the current edge A guide copy.
read_db $::env(EDGE_DB)
set db [ord::get_db_block]
if {[$db getName] ne "npu_edge_a"} {error "wrong block"}
set dst $::env(EDGE_DEST)
set links [open $dst/links.tsv w]
puts $links "bit\tstage\tnet\tdriver\tout_x\tout_y\tsink\tin_x\tin_y\tpin\tmodel"
set paths [open $dst/paths.tsv w]
puts $paths "bit\tbuffers\tfirst_net\tmacro\tpin\tmodel"
set seen {}
foreach bt [$db getBTerms] {
    set input [string map [list \\ {}] [$bt getName]]
    if {![regexp {^f_d\[([0-9]+)\]$} $input -> index]} {continue}
    if {[dict exists $seen $index]} {error "duplicate $input"}
    dict set seen $index 1
    set net [$bt getNet]
    set first [$net getName]
    set driver $input
    set output [lindex [[lindex [$bt getBPins] 0] getBoxes] 0]
    set x [expr {([$output xMin]+[$output xMax])/2}]
    set y [expr {([$output yMin]+[$output yMax])/2}]
    for {set i 0} {$i<160} {incr i} {
        set inputs {}
        foreach it [$net getITerms] {
            if {[[$it getMTerm] getIoType] eq "INPUT"} {lappend inputs $it}
        }
        if {[llength $inputs]!=1} {error "fanout $input $driver [$net getName]"}
        set it [lindex $inputs 0]
        set inst [$it getInst]
        set key [$inst getName]
        set model [[$inst getMaster] getName]
        set pin [[$it getMTerm] getName]
        lassign [$it getAvgXY] ok u v
        if {!$ok} {error "no location $key"}
        puts $links [join [list $index $i [$net getName] $driver $x $y $key $u $v $pin $model] "\t"]
        if {[$inst isBlock]} {
            puts $paths [join [list $index $i $first $key $pin $model] "\t"]
            break
        }
        if {![regexp {^BUF} $model] || $pin ne "A"} {error "unexpected $input $key $model $pin"}
        set driver $key
        set ot [$inst findITerm Y]
        lassign [$ot getAvgXY] ok x y
        if {!$ok} {error "no driver $key"}
        set net [$ot getNet]
    }
    if {$i>=160} {error "too long $input"}
    if {[dict size $seen]%256==0} {puts "BUS_PROGRESS [dict size $seen]"}
}
close $paths
close $links
if {[dict size $seen]!=2048} {error "path count [dict size $seen]"}
puts "BUS_COMPLETE [dict size $seen]"
