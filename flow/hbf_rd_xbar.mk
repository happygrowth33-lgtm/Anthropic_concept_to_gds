# hbf_rd_xbar (PL_LG=7): 6,675 I/O pins (4 read ports <-> 128 plane page buffers) make a square
# 60% floorplan pin-limited (PPL-0024 needs >= 640.8 um perimeter), while a 27 um tall strip is
# horizontal-track-limited (~1,600 M2/M4/M6 tracks for >2,500 crossbar wires).
# 216.0 x 129.6 um (perimeter 691.2 um, ~7,200 pin slots, ~7,600 horiz tracks) clears both limits.
export DIE_AREA  = 0 0 216.0 129.6
export CORE_AREA = 1.08 1.08 214.92 128.52
