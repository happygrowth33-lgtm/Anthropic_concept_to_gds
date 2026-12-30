# Flash-end link to read lanes

The 12f experiment starts with the four accepted R2 lane abstracts, a 9.984 µm channel and the two selected valid drivers. This independent physical trial makes fixed connections on 3,007 nets between the link and the four read lanes. It leaves 322 other channel pins to the main router. It is separate from the unrestricted ORFS global routing run.

| Route | Signals |
|---|---:|
| Straight M5 | 723 |
| Single M6 segment | 714 |
| M5 or M7 spare column and two M6 segments | 1,570 |

The last group includes 1,202 adjacent-track cases, 310 shared columns and 58 power obstructions. Two adjacent M5 tracks are 48 nm apart. Two 24 nm VIA56 cuts on the same row would leave only 24 nm between them. The trial keeps the cuts at least 96 nm apart center to center on each M6 segment.

The proof covers the signal paths, adjacent power and all 6,336 channel pin rectangles from M5 through M7. The DEF comparison covers the whole parent. Removing exactly these 3,007 fixed paths from the re-opened DEF reproduced the saved baseline byte for byte. The geometry connectivity check found 3,007 disjoint terminal pairs, no opens and no shorts. The local GDS checked clean in 22 windows under 266 ASAP7 rules. Unrouted nets, child interiors, lower layers, extraction, timing and block signoff remain outside this check.

## Reproduction

Mount the selected 12f ODB at /tmp/resized.odb and use a writable /work. Use fresh OpenROAD invocations for inspect.tcl, wire.tcl and reopen.tcl. Run the Python steps with the ORFS Python environment.

~~~sh
openroad -no_init -exit -threads 1 inspect.tcl
python3 plan.py /work
openroad -no_init -exit -threads 1 wire.tcl
openroad -no_init -exit -threads 1 reopen.tcl
python3 verify.py /work
python3 /proj/flow/drc_asap7.py /work/channel.gds /work/drc.json 1
python3 view.py /work /work/NPU-flash-link-KO.html
~~~

The independent main-route recovery step in save_before.tcl is inserted after set_dont_use in the ORFS global route script. It writes the first routed state before buffer repair. The short-wire experiment does not replace that state.
