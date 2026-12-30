# Read back all path identities, buffer positions, pin coordinates and changed guides.
set scripts [file dirname [info script]]
source [file join $scripts trace.tcl]
source [file join $scripts .. edge_dump.tcl]
