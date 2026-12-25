# After the repeaters of the long wires are in: they stand on the wires, that is over the macros. Every one goes to the nearest free room, no bin of the
# rows fuller than allowed (room_place.py, `again`); the search window of detailed placement is too small for that. POST_RESIZE_TCL of <block>.mk.
#   ROOM_AGAIN   how full the rows may get now in bands, in channels, in pieces for one repeater: 0.75,0.75,0.55 (0.75 at the edges: 12 cells left over)
#   ROOM_HERD    a list of heights: these registers, and what serves only them, are placed anew first (room_place.py)
source /proj/flow/room_place.tcl
set d $::env(OBJECTS_DIR)/room; file mkdir $d; room_dump $d/net_again.txt
puts [exec /opt/orfs-python/bin/python3 /proj/flow/room_place.py $d/net_again.txt $d/place_again.txt [expr {[info exists ::env(ROOM_AGAIN)] ? $::env(ROOM_AGAIN) : "0.75,0.75,0.55"}] [expr {[info exists ::env(ROOM_HERD)] ? $::env(ROOM_HERD) : "-"}] again 2>@1]
room_load $d/place_again.txt
