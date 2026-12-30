# Verify placements, net attachments, and physical terminals from the PDN-bearing strip.
read_db /tmp/mac/strip.odb
set b [ord::get_db_block]
if {[$b getName] ne "npu_strip" || [llength [$b getInsts]] != 15 || [$b getDbUnitsPerMicron] != 1000} {error "wrong strip trial"}
set f [open /work/placed.tsv w]
set p [open /work/pg.tsv w]
set copies 0
foreach inst [$b getInsts] {
    if {[[$inst getMaster] getName] ne "mac_tile_fp4_core"} {continue}
    set name [$inst getName]
    set box [$inst getBBox]
    set ori [$inst getOrient]
    set count 0
    set spare 0
    set pgs 0
    foreach term [$inst getITerms] {
        set pin [$term getMTerm]
        set k [$pin getName]
        set net [$term getNet]
        if {$net eq "NULL" && ($k ne "x_req" || [$pin getIoType] ne "OUTPUT")} {error "unattached $name $k"}
        set use [$pin getSigType]
        if {$use in {POWER GROUND}} {
            if {[$net getName] ne $k || [$net getSigType] ne $use} {error "supply $k"}
            foreach port [$pin getMPins] {
                foreach shape [$port getGeometry] {
                    puts $p "$ori $k [[$shape getTechLayer] getName] [$shape xMin] [$shape yMin] [$shape xMax] [$shape yMax]"
                    incr pgs
                }
            }
            continue
        }
        if {$net eq "NULL"} {
            set n 0
            set ext 0
            set wire 0
            set attached OPEN
            incr spare
        } else {
            set tags [llength [$net getITerms]]
            set ext [llength [$net getBTerms]]
            set n [expr {$tags+$ext}]
            if {$n==1 && [$pin getIoType] eq "OUTPUT"} {
                incr spare
            } elseif {$n!=2 || ([$net getWire] eq "NULL" && $ext==0)} {error "missing pair $name $k"}
            set wire [expr {[$net getWire] ne "NULL"}]
            set attached [$net getName]
        }
        set m [lindex [$pin getMPins] 0]
        if {[llength [$pin getMPins]]!=1 || [llength [$m getGeometry]]!=1} {error "unexpected geometry"}
        set layer [[[lindex [$m getGeometry] 0] getTechLayer] getName]
        set r [$term getBBox]
        puts $f "$ori $k [$pin getIoType] $layer [$r xMin] [$r yMin] [$r xMax] [$r yMax] $n $wire $ext $attached"
        incr count
    }
    puts "MAC_COPY $name $ori [$box xMin] [$box yMin] [$box xMax] [$box yMax] $count $spare $pgs"
    incr copies
}
close $f
close $p
if {$copies!=2} {error "missing tile"}
puts "STRIP_EXPORTED"
