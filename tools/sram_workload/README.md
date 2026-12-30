# SRAM port use in the 18 pending layouts

A direct 1RW replacement is a candidate for **64 of 341** synthesized SRAM instances when the HBM benchmark uses its default 9,375 Mb/s per pin and slow timing. **Zero** qualify across all tested settings. Keep the production 1R1W interfaces for now. Only disposable RTL copies were modified.

The inventory counts one instance of each pending block and excludes logic inside child macros. Nine of the 18 blocks directly instantiate 95 logical memories split over 341 physical columns. This is a count of layout templates. Multiplying by the number of channels or tiles in a product would give a different denominator.

## Reproduce

From the project root with Python 3.10 or newer, run the following to regenerate the summary tables from the retained samples.

```sh
python3 tools/sram_workload/analyze.py
```

To repeat the simulations, use the project's Verilator, cocotb, NumPy and jq environment. The recorded run used Verilator 5.054 and cocotb 2.1.0. Use a new scratch directory. Reusing a nonempty work tree could mix builds, so the preparation step refuses to overwrite it.

```sh
scratch=$(mktemp -d)
bash tools/sram_workload/run.sh "$scratch"
python3 tools/sram_workload/analyze.py --logs "$scratch/logs"
```

Use `--lay-home build/lay` with the analyzer to refresh the mapping when all nine synthesis jobs and their source hashes are available. It checks each recorded source file and the macro counts in `results/layout_trials/sram_usage.json`. The original netlist digests are in `results/layout_trials/sram_ports/netlists.json`. That directory also contains the following data.

- `mapping.csv` links each synthesized column to a logical memory. Each 2,048-bit HBM lane has 16 columns sharing the port controls.
- `samples.csv` stores port counters by test run and logical path. Read and write counts include every clock at the memory interface, including initialization. A masked write counts only if it changes at least one enabled bit position, regardless of the old value. The empty mask and partial mask counters remain separate. Counters can include initial activity before reset. Every excluded path at nominal settings has at least five overlaps, including distinct-address overlaps.
- `instances.csv` groups replicas of the same template. The nominal set includes engine, attention and HBF tests and the default HBM replay, controls and mixed traffic. Extended counts include the two alternate HBM replays and the other 11 mixed-rate runs. A conflict in any replica disqualifies the corresponding logical memory and all its columns. Unexercised ports cannot qualify. The replica counts are summed across runs. The event counts are summed across logical memory ports without weighting them by column count.
- `runs.json` gives test counts, M4 profile metrics, baseline-to-trial pairs and the negative control. `hbm_conditions.csv` gives simultaneous accesses by buffer, rate and timing in the mixed traffic sweep.

## Evidence and limits

A conflict is a read and an effective write in the same cycle of the same memory, even at equal addresses. This screen holds the interface, latency, scheduling and banking fixed. A zero in sampled traffic cannot prove mutual exclusion for every future input.

* The HBM experiment replays both stored `m4_ROWS2_HA_W17_gap_{a,b}.json` profiles with and without attention block traffic. The replay uses the recorded rate histories. These are simulation records, with no hardware capture. The R and K return buffers each contribute 32 physical 16 × 128 SRAMs. Their combined conflicts are 0 at 9,375 slow, 881,534 at 9,375 ccdl4, and 1,128,692 at 11,000 fast. The write buffer conflicts 219,310 times even in the first replay.
* `prepare.py` replaces R and K in the second simulation tree with a shared address, one operation per clock, held read output and a fatal overlap assertion. The four nominal M4 profiles, 20 controller tests and six nonconflicting 200 µs mixed tests passed with matching port counts. The reported nominal M4 metrics matched too. The 11,000 fast mixed test deliberately trips the assertion. The corresponding dual-port run passes. End-to-end counters and the testbench checks apply to these runs, with no claim of universal equivalence.
* The engine uses the M4 even and V4.1-Flash Zipf speed benches. Four simulated channels use timing stand-ins, reduced activation input loading and the MAC's actual per-row activation request pipeline in place of the row-zero shortcut. The attention performance bench uses 128 rows, BANK_LG=6 and NR=64. The HBF tests exercise the read core and the write path separately. Mixed forwarding traffic uncovered five conflicts in u_flist and 333 in u_there that simpler tests missed.
* The 64 nominal candidates total 16 KiB and occupy 9,937.35 µm² of the 1,176,150.73 µm² of current SRAM LEF shapes. This is 0.845% of template SRAM area. There is no 16 × 128 match among the 36 [public ASAP7 0.0 LEFs](https://github.com/The-OpenROAD-Project/asap7_sram_0p0/tree/c578d6cf358145705c6dda52320cec1668ce1f0c/generated/LEF). The two exact depth/width matches, 512 × 32 and 1,024 × 72, are 39.3% and 44.0% smaller by LEF area, respectively. Both need concurrent access in the measured runs and the former needs bit writes. No physical area saving, timing closure or macro substitution is claimed.

## Macro area audit

The inventory in `results/layout_trials/openfin_area/screen.csv` compares the
current outlines to the **array only** of the 8T 2RW cell measured in
[OpenFinRAM PR 11](https://github.com/shao-chien-lu/OpenFinRAM/pull/11).
Repeat the inventory from the project root with
`python3 tools/sram_workload/openfin_area.py`. It verifies the original LEFs
and applies separately recorded trial outlines. There are 96 instances below
the 2RW array area. Dedicated 1R1W cells may have a different pitch.

To regenerate the physical measurements, pass the generated single-bank GDS
files and keep their same-stem LEF files alongside. Install `gdstk` in the
Python environment used for this step. The macro name encodes the number
of physical wordlines with a 4:1 column mux. The measurement counts every
repeated placement and checks the 100/0 nominal cell boundaries. For example,

```sh
python3 tools/sram_workload/openfin_area.py --out /tmp/area-review \
    --main "$MAIN"/results/sram_x4x128x1_*/*.gds \
    --ab6 "$TRIAL"/results/*/*.gds \
    --pr11 "$DUAL"/results/*x32x1*/*.gds "$DUAL"/results/*x14x1*/*.gds
```

MAIN is upstream OpenFinRAM b1fcef5e402df2748729bf2199f3ce3f38f8a6d8.
TRIAL is an isolated copy using the input half-row count for the top and
bottom vertical dummy runs on each side, with the same count in their width
expression. DUAL is PR 11 at a7eac15ce39e177ba68aab55bdc5170067cf4634.
The 16×128 6T run uses `--num-wls 2 --num-data-bits 128 --num-banks 1
--openroad --skip-characterization`. The original and modified 6T layouts
both short the supplies in geometric extraction. Use these measurements for
diagnosis only. A 16×128 2RW build exceeds the driver limit. The sum of four
16×32 2RW macros omits interconnect and channel space.

`cts_occupancy.csv` holds the core and other placed cells fixed and changes
only the 16×128 instances at CTS. Its percentages are area checks. Physical
fit, pin access, timing and usability still require validation.
`layout-18.csv` and its JSON counterpart record one timestamped run snapshot.
