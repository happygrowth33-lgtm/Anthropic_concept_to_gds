read_db /work/short.odb
set db [ord::get_db_block]
if {[$db getName] ne "npu_flash_end" || [llength [$db getInsts]]!=38290} {error "wrong database"}
set routes [open /work/routes.tsv r]
gets $routes header
set done {}
while {[gets $routes line]>=0} {
    set key [lindex [split $line "\t"] 0]
    set n [$db findNet $key]
    if {$n eq "NULL" || [$n getWire] eq "NULL" || [llength [$n getITerms]]!=2 || [llength [$n getBTerms]]} {error "missing wire $key"}
    dict set done $key 1
}
close $routes
foreach n [$db getNets] {
    if {[llength [$n getGuides]] || ([$n getWire] ne "NULL" && ![dict exists $done [$n getName]])} {error "unplanned net [$n getName]"}
}
if {[dict size $done]!=3007} {error "lost net"}
write_def /work/routed.def
puts "LINK_REOPENED [dict size $done]"
