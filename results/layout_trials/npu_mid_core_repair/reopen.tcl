set base $::env(MIDOUT)
read_db $base/full.odb
set db [ord::get_db_block]
for {set i 0} {$i<2048} {incr i} {
    set in [$db findBTerm [format {by_i[%d]} $i]]
    set out [$db findBTerm [format {by_o[%d]} $i]]
    set net [$in getNet]
    if {[$out getNet] ne $net || [$net getWire] eq "NULL" || [llength [$net getITerms]] || [llength [$net getBTerms]]!=2} {error "route $i"}
}
write_def $base/full.def
puts "MID_REOPENED 2048"
