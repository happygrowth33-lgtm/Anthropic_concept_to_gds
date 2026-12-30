read_db $::env(EDGE_DB)
set db [ord::get_db_block]
if {[$db getName] ne "npu_edge_a"} {error "wrong block"}
set targets [open $::env(TARGETS) r]
set f [open $::env(ENABLE_PINS) w]
puts $f "net\tdriver\tout_x\tout_y\tsink\tin_x\tin_y\tmodel"
while {[gets $targets line]>=0} {
    set n [lindex [split $line] end]
    set net [$db findNet $n]
    if {[llength [$net getBTerms]] || [llength [$net getITerms]]!=2} {continue}
    set op {}
    set ip {}
    foreach it [$net getITerms] {
        set p [[$it getMTerm] getName]
        if {$p eq "Y"} {set op $it}
        if {$p eq "A"} {set ip $it}
    }
    if {$ip eq {} || $op eq {}} {continue}
    lassign [$op getAvgXY] a x y
    lassign [$ip getAvgXY] b u v
    if {!$a || !$b} {error "missing position"}
    set sink [$ip getInst]
    puts $f [join [list $n [[$op getInst] getName] $x $y [$sink getName] $u $v [[$sink getMaster] getName]] "\t"]
}
close $targets
close $f
source [file join [file dirname [info script]] .. edge_dump.tcl]
puts "ENABLE_DUMP_OK"
