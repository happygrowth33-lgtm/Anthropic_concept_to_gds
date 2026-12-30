# Audit the exact terminal geometry and the routed DB from the two-port tile.
read_db /work/results/asap7/attn_tile/base/6_final.odb
source /proj/flow/npu_strip_geo.tcl
check_placement -placeable -verbose
set fd [open /tmp/tile/geometry.tsv w]
set pins [open /tmp/tile/terminals.tsv w]
set internal 0
set ext 0
set spare 0
puts $fd "net\tlayer_a\tax\tay\tlayer_b\tbx\tby\tupper_edge_a\tlower_edge_b"
foreach net [$::sg_block getNets] {
    if {[$net getSigType] in {POWER GROUND}} {continue}
    set terms [$net getITerms]
    set ports [$net getBTerms]
    if {[llength $terms]+[llength $ports]<2} {incr spare; continue}
    if {[llength $terms]==1 && [llength $ports]==1} {
        if {[sg_pin [lindex $terms 0]] ne [sg_port [lindex $ports 0]]} {error "detached port"}
        incr ext
        continue
    }
    if {[llength $terms]!=2 || [llength $ports] || [$net getWire] eq "NULL"} {error "missing pair"}
    set a [sg_pin [lindex $terms 0]]
    set b [sg_pin [lindex $terms 1]]
    if {[lindex $a 3]>[lindex $b 3]} {lassign [list $a $b] b a}
    lassign $a la ra ax ay
    lassign $b lb rb bx by
    puts $fd [join [list [$net getName] $la $ax $ay $lb $bx $by [lindex $ra 3] [lindex $rb 1]] "\t"]
    foreach term $terms {
        lassign [sg_pin $term] layer box
        puts $pins [join [list [$net getName] [[$term getInst] getName] [[$term getMTerm] getName] $layer {*}$box] "\t"]
    }
    incr internal
}
close $fd
close $pins
if {$internal!=34987 || $ext!=3099 || $spare!=1572} {error "counts $internal $ext $spare"}
write_def /tmp/tile/base.def
puts "TILE_INSPECT $internal internal $ext external $spare unused"
