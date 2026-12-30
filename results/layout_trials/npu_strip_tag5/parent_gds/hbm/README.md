# HBM and spine insertion in the tag5 strip and R4 channel

The parent-only strip contains pin shapes for fifteen child instances. The first insertion replaces the HBM interface with the accepted pair stream. The second inserts the accepted rst3 spine at the origin. Both operations preserve the other structures and separate leaf structure names. The top cells are `npu_strip_hbm_spine_trial` and `npu_channel_r4_hbm_spine_trial`. The [strip record](spine/measured/strip.json) and [channel record](spine/measured/channel.json) identify the input and output streams by SHA-256.

## Evidence

* [Pin comparison](spine/measured/pins.json) covers 10,146 HBM and 48 spine metal contacts.
* [Connectivity](spine/measured/electrical.json) compares 162,077 physical probes on M1–M8. All probes touched metal. The 21 changes in electrical grouping agree with shared design connections. There were no unexpected splits or merges. Each supply remained connected.
* [HBM comparison](measured/drc.json) used 27 windows covering the HBM footprint with an additional 2 µm on all sides. The result reproduces 19,208 markers in the standalone HBM. The previous strip had none in this area.
* [Spine comparison](spine/measured/column.json) covers the full spine in 220 windows per input. The integrated strip has exactly the 28 markers from the HBM strip and 105 from the standalone spine. In both comparisons, rule, bounding box and marker geometry are matched with multiplicity. These checks use 265 rules and exclude latchup.
* [KLayout readback](spine/measured/readback.json) checks the channel dimensions, 397,008 V8 locations and 216 M9 straps. The channel has 285 defined structures.

## Scope

Thirteen strip instances still have pin-only geometry. Six SRAM types account for 56 instances with no internal GDS. Channel timing, IR drop, device LVS and full top-level DRC are outstanding. Neither integration changes the number of accepted blocks.

The NPU-HBM-Spine-Verification archive includes the window files and offline replay commands for both comparisons. The final streams are distributed separately.
