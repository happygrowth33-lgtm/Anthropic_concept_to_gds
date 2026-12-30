# Routed npu_flash_end trial with R2 read lanes

The top block uses four accepted R2 read lanes, one link host and one UCIe adapter wrapper. [The measured results](summary.json) cover the whole parent with the six child instances represented by their timing models. This layout is still under review.

## Physical checks

OpenROAD reported 8,785, 3,057, 2,572, 5 and 0 detailed routing violations in successive completed passes and zero antenna net and pin violations. The banded filler script failed on a row boundary. Starting again from a clean copy of the routed database with PRE_FILLCELL_TCL cleared let the standard whole-block filler step place 318,267 cells. The placement check passed. OpenRCX extracted 29,225 nets, 229,779 RC segments and 250,650 couplings.

KLayout read back the merged GDS. The [geometry comparison](geometry.json) checks the physical dimensions of 649.728 × 1,346.544 µm and the positions and orientations of all six child instances. The DEF database unit is 1 nm and the GDS unit is 0.25 nm. The top level has 358,595 component references across 69 masters and 558,358 via references across 18 masters. The per-master counts agree with the DEF. To repeat this check, run geometry.py in the KLayout Python environment with the folder containing 6_final.def and 6_final.gds as the first argument and the destination JSON file as the second.

The two SRAM types ram2p_4096x128 and ram2p_64x127 have empty physical interiors in the merged stream. The trial still needs independent full-layout connectivity, design-rule and equivalence checks. The read-back check is limited to the quantities above.

## Project timing at 1 GHz

| Corner | Internal setup (ps) | Setup with common I/O budget, pins only (ps) | Internal hold (ps) | Transition violations |
|---|---:|---:|---:|---:|
| TT | −219.0 | +79.8 | −90.8 | 171 |
| FF | +56.5 | +208.9 | −92.3 | 55 |
| SS | −761.4 | −183.5 | −147.7 | 2,652 |

Project STA uses the extracted SPEF, corner-specific child Liberty files and the project sign-off constraints. The generic ORFS report uses a different timing setup and reports −362.52 ps. The worst TT setup path goes from lane 0 wr_o[128] to link wr_a[0]. The worst TT hold path carries r_data[432] from the link back to lane 0. Both directions need correction. The compressed logs and source digests are recorded here for comparison with the next run.

## Clock adjustment limits

[Window analysis](window.json) uses a fresh read of the same routed database and SPEF. The project internal setup and hold slacks were reproduced at all three corners. The two-way interfaces cover 808 endpoints at the link and 2,224 endpoints in the four lanes, including all 2,048 read-data inputs. Each path set has one worst path per endpoint in each direction for setup and hold.

At fixed data delays and clock slews, let x be the change in link clock arrival relative to a particular lane. Write setup and read hold gain x. Read setup and write hold lose x. The lower bound is the larger of the write setup and read hold deficits. The upper bound is the smaller of the read setup and write hold slacks. These bounds consider only the lane and link paths. Each pair of clocks is treated independently.

| Lane | TT lower bound (ps) | TT upper bound (ps) | Maximum possible worst slack (ps) | Minimum combined setup improvement needed (ps) |
|---:|---:|---:|---:|---:|
| 0 | 218.98 | 154.44 | −32.27 | 64.54 |
| 1 | 123.75 | 187.41 | +31.83 | 0 |
| 2 | 126.52 | 116.48 | −5.02 | 10.04 |
| 3 | 189.77 | 97.26 | −46.25 | 92.50 |

The common limiting signals are the outgoing write address wr_o[128] and the returning r_valid. Moving a clock alone cannot meet both TT setup checks for lanes 0, 2 and 3. The FF constraints allow some clock movement on each pair. No lane has a feasible SS interval at 1 GHz. Other paths constrain the parent as well. The TT full internal scan counted 16 negative setup endpoints including four clock-enable inputs outside these interfaces and 873 negative hold endpoints including 845 on the link-to-lane paths. The independent clock bounds do not imply that any physical clock change will achieve them.

## Physical trace inside the R2 read lane

[The address trace](lane_probe.json) reopens the accepted lane database and its SPEF read-only. The original TT timing summary matches before sweeping the external load at wr_o[128]. A 20.7 fF lumped load approximates the capacitance printed in the parent's TT path. The lane output arrives at 1,389.817 ps from the child clock origin. The parent model's distributed load calculation gives a 1,388.3 ps macro arc followed by 3.4 ps on the parent wire. The two calculations differ slightly. Decreasing the lumped load to 5.76 fF gives 1,379.497 ps, a gain of 10.320 ps. The smaller load is a sensitivity test. The existing receiver pin alone is rated at 19.3161 fF.

The register clock arrives at 839.959 ps. The QN output of the write register arrives at 894.801 ps. Ten routed connections link it to the pin. Net25178 (241.398 µm, 14 vias) and the output buffer pb_253 account for a 181.355 ps increment. Net18464 (160.494 µm, 60 vias) and wire18466 contribute another 111.555 ps. Each increment includes the receiving cell delay. Centerline lengths exclude patch rectangles. The next routing trial should target these stages in a separate lane copy, then recheck the child setup and hold margins and all parent interfaces. No accepted view was edited.

## Alternate lane routing

The [write-address trial](address/README.md) changes two wires inside a copy of the read lane and characterizes all four instances in this parent. Its TT interface bounds are feasible on all four lanes. The top-level stream and the accepted R2 lane above are still the reference files. The alternate lane, subsequent write-valid experiment and fixed-RC clock screens are separate measurements.
