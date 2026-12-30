# hbf_dat V4 timing experiments at 1 GHz

These are disposable pre-fill experiments. The routed trial and the Hold1 GDS files have no setup buffer edits. No approval or new parasitic extraction is implied.

## Write planner enable

The worst internal setup path in the routed trial launches from u_wr.u_pln.we_valid and ends at the splitgate__115027__33736 clock gate enable. The reported values below are TT screens using the same extracted SPEF and the same 24 libraries. Start from the eight-net trial and apply hold/one.tcl for the common Hold1 baseline.

| Trial | Setup slack (ps) | Hold slack (ps) | Total negative setup slack (ps) |
| --- | ---: | ---: | ---: |
| Hold1 | −19.6910 | +0.5698 | −52.7407 |
| Hold1 plus two larger buffers | −26.3072 | +0.5698 | −72.5892 |
| Hold1 plus one smaller buffer | −16.0200 | +0.5698 | −41.7275 |

The larger pair is place25041 and place25038, both changed from BUFx12f to BUFx16f. The alternative at wire32254 changes BUFx16f to BUFx12f at the same origin and orientation. OpenROAD checked the placement and pin net identities in both trials. Only the second option improved internal setup. It leaves a 216 nm site gap that needs refilling. Check contact geometry, routing, extraction, equivalence, and all corners before adopting it. The timing screens cannot establish that every VIA12 landing is legal.

The sites.py and library.py screens are geometric and electrical filters. Of 37 candidates over 13 stages, 34 were in the table ranges. None of those 34 reduced the modeled cell fall delay at any of the four sampled slews. A wire-only load excludes receiver capacitance and distributed effects. For wire32254 the net32252 wire capacitance was 0.207114 fF, outside the lookup range, so the experiment used OpenSTA directly. No extrapolated lookup was used.

## Project timing constraints

The routed trial's independent timing section of signoff.tcl gives TT setup −19.7 ps internally and −53.3 ps at the 200 ps per pin interface budget. Its own interface constraints give −3.3 ps through the block. Changes in the planner path cannot establish interface timing. The 198 slew violations on 138 signal nets also need physical work. No pin constraint was relaxed.

Run slews.py with changed.def, measured.spef, the signoff-TT log, stream/measured/signoff-TT.json, measured/seventh.json and the output path. It uses the DEF reader from verify.py and change.py. Of 117 two-pin nets with two VIA12 landings, 22 exceed twice their Manhattan span. The worst transition is 1100.3 ps on wire30865/A, against a 320 ps limit. Net net30864 spans 186.264 µm but routes over 437.470 µm and 212 vias. The OpenRCX wire load is 78.7433 fF and the SPEF resistor sum is 11.437 kΩ. A direct path might be obstructed. The span comparison does not predict the result of rerouting.

## Isolated reroute of net30864

The starting point is the routed trial without the Hold1 cell change. The 7 × 188 µm check covers the entire new path. The old path extends outside the checked box. Every other signal retains its exact DEF representation and the netlist matches. Both VIA12 contacts on the existing endpoints are preserved. The other design variants have not been combined with this one.

| Route | Length (µm) | Vias | OpenROAD markers in the same box |
| --- | ---: | ---: | ---: |
| Selected V4 trial | 437.470 | 212 | 0 |
| First shorter path | 193.896 | 20 | 13 |
| Second shorter path | 194.280 | 20 | 0 |

The rejected first route introduced cut spacing and line-end markers around three V6 locations. The second search excluded those three grid positions. It increased the extra spacing parameter from 14 to 34 nm. The resulting search path is supplied in setup/net30864/second/path.txt in the verification archive. The region check used a fresh load of the selected routed trial and a single in-memory dbWire replacement. The separate readback re-opened that saved ODB and re-exported DEF and Verilog. The new DEF is a pre-fill experiment. The two published GDS files remain unchanged.

To generate the second route on the same checkpoint, use channel.py on changed.def, measured/seventh.json and stream/measured/geometry.json and send its obstacle output followed by second/exclude.txt to the search program. Build the search program by running track_search.py on routes.cpp then compiling the resulting C++ file with C++17. Its arguments are /dev/stdin net30864 2 102141 92655 2 103725 277335 2400 34 99000 111000. The path, generated operations, scoped check script and logs are included in the archive. No timing or whole-block clearance follows from this local comparison.

## Short2 with fresh parasitics

[Measured timing](measured/short-tt.json) uses a new OpenRCX extraction after reloading the second routing database. [SPEF totals](../fast/measured/short-rcx.json) show 78.7433 → 38.4886 fF of wire capacitance and 11.44 → 2.67 kΩ summed resistance. STA at the same TT libraries and project constraints found a transition of 156.83 ps on wire30865/A, down from 1,100.3 ps. Its limit is 320 ps. This was the only pin to clear and no new pin violated the limit. Internal setup remains −19.7 ps, the pin rule gives −53.3 ps and internal hold moved from −2.8 to −2.9 ps.

The [additional channel routes](../fast/README.md) start from this database and require independent measurements.
