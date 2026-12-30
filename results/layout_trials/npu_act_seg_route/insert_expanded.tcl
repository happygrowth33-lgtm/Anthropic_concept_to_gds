# Reuse the exact checks and cell choices of the 2,763-site plan for the expanded
# matching. Work on a throwaway copy of the ODB. No GDS/ODB output is produced.
set fp [open /tmp/diag/insert.tcl r]
set trial [read $fp]
close $fp
if {[regexp -all {measured/repeaters\.tsv} $trial] != 1} {error "unexpected original script"}
if {[regexp -all {N!=2763} $trial] != 1} {error "missing original count guard"}
eval [string map [list measured/repeaters.tsv measured/expanded.tsv N!=2763 N!=2786] $trial]
