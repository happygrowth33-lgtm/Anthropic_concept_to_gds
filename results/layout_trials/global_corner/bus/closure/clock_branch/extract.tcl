# Extract an isolated clock load model. Only use it to screen delay candidates.
read_db $::env(EDGE_DB)
set db [ord::get_db_block]
if {[$db getName] ne "npu_edge_a" || [llength [$db getInsts]]!=64977} {error "incorrect parent"}
set root [$db findBTerm clk]
set pending [list [$root getNet]]
set cells {}
set nets {}
set stats {}
while {[llength $pending]} {
    set n [lindex $pending end]
    set pending [lrange $pending 0 end-1]
    set name [$n getName]
    if {[dict exists $nets $name]} {error "loop or repeated driver $name"}
    dict set nets $name 1
    foreach pin [$n getITerms] {
        if {[[$pin getMTerm] getIoType] ne "INPUT"} {continue}
        set inst [$pin getInst]
        set m [[$inst getMaster] getName]
        set id [$inst getName]
        set term [[$pin getMTerm] getName]
        dict incr stats "$m/$term"
        dict set cells $id 1
        if {[regexp {^DFF} $m] && $term eq "CLK"} {continue}
        if {[$inst isBlock] && $term eq "clk"} {continue}
        if {![regexp {^(ICG|BUF|INV|CKINV)} $m]} {error "unexpected clock load $id $m $term"}
        foreach p [$inst getITerms] {
            if {[[$p getMTerm] getIoType] eq "OUTPUT" && [$p getNet] ne "NULL"} {lappend pending [$p getNet]}
        }
    }
}
puts "CLOCK_STATS $stats"
puts "CLOCK_MODEL [dict size $cells] [dict size $nets]"
if {![dict exists $nets clknet_1_0_0_clk_regs]} {error "missing branch"}
# Preserve the loaded clock nets, their placed cells, memory boundaries and guides.
foreach x [$db getBTerms] {if {$x ne $root} {odb::dbBTerm_destroy $x}}
foreach i [$db getInsts] {
    if {![dict exists $cells [$i getName]]} {odb::dbInst_destroy $i}
}
foreach n [$db getNets] {
    if {[$n getSigType] ni {POWER GROUND} && ![dict exists $nets [$n getName]]} {odb::dbNet_destroy $n}
}
puts "FINAL_MODEL [llength [$db getInsts]] [llength [$db getNets]] [llength [$db getBTerms]]"
if {[llength [$db getInsts]]!=[dict size $cells] || [llength [$db getBTerms]]!=1} {error "incorrect extracted model"}
write_db $::env(EDGE_DEST)/clock.odb
puts "MODEL_SAVED"
