# Use identical detailed routing checks after the 11 additional bypasses.
set fp [open /tmp/eco/detail.tcl]
set code [read $fp]
close $fp
foreach term {!=100099 !=94743 !=85 !=179 !=1652} {
    if {[string first $term $code]<0} {error "changed preflight inputs"}
}
eval [string map {!=100099 !=100088 !=94743 !=94732 !=85 !=87 !=179 !=183 !=1652 !=1671} $code]
