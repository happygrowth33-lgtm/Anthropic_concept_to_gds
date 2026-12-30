# Trial only. Inputs are read-only. Use original extracted interconnect for
# sensitivity, without exporting a replacement netlist, layout or timing view.
set f [open /tmp/diag/measured/drivers.tsv r]
set gates [ord::get_db_block]
set to [[ord::get_db] findMaster BUFx6f_ASAP7_75t_R]
if {$to eq "NULL"} {error "missing target master"}
set n 0
proc connections {i} {
    set list {}
    foreach t [$i getITerms] {
        set net [$t getNet]
        lappend list [list [[$t getMTerm] getName] [expr {$net eq "NULL" ? "-" : [$net getName]}]]
    }
    return [lsort $list]
}
while {[gets $f line]>=0} {
    lassign [split $line "\t"] inst m net endpoint old
    set gate [$gates findInst $inst]
    if {$m ne "BUFx3_ASAP7_75t_R" || $gate eq "NULL" || [[$gate getMaster] getName] ne $m} {error "invalid source $inst"}
    set y [[$gate findITerm Y] getNet]
    if {[$y getName] ne $net || [llength [$y getITerms]]!=2} {error "mismatch at $inst $net"}
    set pins [connections $gate]
    $gate swapMaster $to
    if {[connections $gate] ne $pins || [[$gate getMaster] getName] ne "BUFx6f_ASAP7_75t_R"} {error "wrong pins at $inst"}
    incr n
}
close $f
if {$n!=1462} {error "incomplete driver set"}
puts "DRIVE_TRIAL $n"
