# Trace all measured TT transition violations back to the unchanged GRT guides.
read_db $::env(EDGE_DB)
set db [ord::get_db_block]
set name [$db getName]
if {$name ni {npu_edge_a npu_edge_b hbf_dat}} {error "not an edge check"}
set pins [open ./violations.tsv r]
set labels [open $::env(TARGETS) w]
set ends [open ./endpoints.tsv w]
puts $ends "net\tinst\tcell\tpin\tdir\tx\ty"
set seen {}
set n 0
while {[gets $pins rec]>=0} {
    lassign [split $rec "\t"] pin limit value
    set idx [string last / $pin]
    if {$idx<1} {error "unexpected pin $pin"}
    set obj [string range $pin 0 [expr {$idx-1}]]
    set term [string range $pin [expr {$idx+1}] end]
    set inst [$db findInst $obj]
    if {$inst eq "NULL"} {
        set inst [$db findInst [string map [list {[} {\[} {]} {\]}] $obj]]
    }
    if {$inst eq "NULL"} {error "instance $obj"}
    set t [$inst findITerm $term]
    if {$t eq "NULL"} {error "pin $pin"}
    set net [$t getNet]
    set key [$net getName]
    puts "TARGET $pin $key"
    puts $labels "TARGET $pin $key"
    incr n
    if {[dict exists $seen $key]} {continue}
    dict set seen $key 1
    foreach it [$net getITerms] {
        lassign [$it getAvgXY] ok x y
        if {!$ok} {error "location $pin"}
        set i [$it getInst]
        set mt [$it getMTerm]
        puts $ends [join [list $key [$i getName] [[$i getMaster] getName] [$mt getName] [$mt getIoType] $x $y] "\t"]
    }
    foreach bt [$net getBTerms] {
        set all [$bt getBPins]
        if {[llength $all]!=1} {error "boundary pin $key"}
        set box [lindex [[lindex $all 0] getBoxes] 0]
        set x [expr {([$box xMin]+[$box xMax])/2}]
        set y [expr {([$box yMin]+[$box yMax])/2}]
        puts $ends [join [list $key PORT [[$box getTechLayer] getName] [$bt getName] [$bt getIoType] $x $y] "\t"]
    }
}
close $ends
close $pins
puts "EDGES_DONE $name pins=$n nets=[dict size $seen]"

close $labels
source $::env(GUIDE_TCL)
