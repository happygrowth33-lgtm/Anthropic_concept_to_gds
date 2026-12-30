# HBF DAT timing after the 69 guide changes

These are estimates from the guided database at 1 GHz with the original 11 SRAMs. No endpoints moved. The independent OpenROAD read in [preflight.log](preflight.log) checked 69 changed routes, 146 access rows and 1,462 selected guide records. The original detailed route is a separate run. Its marker counts do not measure the new guides.

| Corner | Pins above 320 ps before → after | Common setup slack after | Hold slack after |
| --- | ---: | ---: | ---: |
| TT | 50 → 0 | +12.9564 ps | +35.4508 ps |
| SS | 56 → 6 | −254.3837 ps | +63.2093 ps |
| FF | 49 → 0 | +105.3845 ps | +19.2050 ps |

The changes introduce no new slew offenders. Common worst setup and hold are unchanged at all three corners. SS total negative setup slack improves from −98,267.13 to −94,305.55 ps. The six remaining transition failures already existed. The worst is wire15245/A at 372.7 ps against 320 ps. The remaining work includes SS timing, detailed routing and extracted verification. Do not promote the guide trial.

The [timing record](timing.json) names the remaining pins. The [routing record](progress.json) distinguishes rechecked totals from passes with saved rule boxes. Pass 43 of the original had 14 findings, including 8 shorts. The last available full set of boxes at this snapshot is pass 41, where all 11 were within 1 µm of an SRAM edge.

Recheck the two sets of log and input fingerprints from this directory using Python 3.11 or later.

~~~sh
python3 -B ../../edge_relief/timing.py ref . . TT SS FF
python3 -B report.py HBF-DAT-corners-KO.csv
~~~
