> **Notes of the designer of this block**, written for the other designers while the work went on. `$S` = their scratch folder, which is not in this repository.

# Block `attn`: FP8 matrix and attention tile of the NPU (rtl/attn, tb/attn)

State 2026-12-25: RTL complete, every result bit-exact against an exact reference, all modules synthesised.

## Requirements and where they come from
M4 = `$S/research/m4_main/2612.11484.txt`, brief = `docs/design/attn.md`.

| # | Requirement | Source | State |
|---|---|---|---|
| R1 | 128 query heads share one 256-byte FP8 vector per token: key = vector, value = its last 192 numbers | M4 2.1, l. 320-345, eq. 1 | met |
| R2 | exact softmax attention over 2,048 tokens = 128 blocks of 16, scores / sqrt(256) | M4 2.1, l. 293, 346-363, eq. 2; 4.2, l. 1713-1719 | met |
| R3 | tokens beyond the query's position do not count: length 0..16 per block | M4 eq. 2 (j <= i); brief step 3 | met |
| R4 | E4M3 without block scaling for q, k, v; attention projections and shared expert in FP8 | M4 2.4.2, l. 659-665 | met |
| R5 | a block of 16 x 256 bytes = 4 KiB is the unit of memory traffic | M4 3.1, l. 890-892 | met |
| R6 | online softmax, old sums rescaled when the maximum rises; blocks come in falling index score | M4 3.3.1, l. 1304-1318 | met |
| R7 | arithmetic steps 1-7, bit for bit | brief, "Arithmetic" | met; step 7 by division |
| R8 | row = 64 multipliers, 64-byte beat per cycle, one row per cycle, 128 rows | brief, "Row", "Tile" | met |
| R9 | matrix product exact, inputs a multiple of 64 up to 7,168 in one go, optional partial sum | brief, MATMUL | met, up to 8,192 |
| R10 | 112 cycles per block, K0 K1 V0 K2 V1 ..., above 98 % busy | brief, ATTEND, Proof | met, 100 % |
| R11 | operand RAM outside the row, 128 x 512 bits, double-buffered | brief, Modules | met; half is enough |
| R12 | KV buffer fed by 256-byte words with tags, blocks in any order | brief; `rtl/hbm/hbm_ctrl.sv` port K | met; ports fit, not simulated together |
| R13 | codes 0x7F and 0xFF never appear, asserted | brief step 0 | met |
| R14 | 1 GHz, <= 870 ps after synthesis without wires, no RAM in hardened modules | common.md rules 3, 5 | met, typical corner; row also with wires |

MSA2 equation by equation (M4 l. 320-445): (1) products with W_Q and W_KV: this tile; norm and rotary part: `rtl/vec/norm_rope_q8.sv`. (2) softmax attention and
W_O: this tile. (3) index projections: this tile, then `norm_rope_q8`. (4) pooling of four index keys by a softmax: planned in `soc.md` (sections 10 and 21, point 16) as a step of the vector program, not built yet. (5) scores on FP4 rows, then `block_topk`. (6) norm of the layer's input: `norm_rope_q8`.
(4) fits this tile without a change: an attention job of one row and one block, length 4, keys in numbers 64..191, the learned query times sqrt(2) as q.
Measured (`TESTCASE=index_pooling python tb/attn/run.py perf ROWS=8`): 64 windows, 117 cycles each, 3.5% from float64, at most 7.1%; one window per four tokens is 0.04% of the attention path.

## Architecture
```
 jobs, block list -> attn_seq --beats, one per cycle--> row 0 -> row 1 -> ... -> row 127     fp8_row: 64 multipliers, exact sums
 HBM port K <------> attn_kvbuf (8 blocks, 64 RAMs) ----^        |                          each row: 2 operand RAMs outside
 operands ---------> attn_load ------------> operand RAMs        +-> attn_exp (one per 4 rows): scores -> s, m, D, P, den
                                                                 +-> attn_gather (8 rows) -> attn_yport (64 rows): sums, 52 bit
                                                                                          -> attn_norm: quotients, BF16
```
- **One stream for both kinds of job.** The other operand of a beat is a word of the operand RAM (matrix product, key pass) or the 16 probabilities
  of the block (value pass). Numbers travel decoded, {s, e, significand} = 9 bits, so no row decodes them again.
- **Value pass on its side.** The brief sketches one token per 3 beats with 192 accumulators in flip-flops. Here a beat holds 4 value dimensions of all
  16 tokens: the row makes four dot products of 16 with the same adder trees as in the key pass and adds each to its running sum. Same 48 beats, same
  integers. The 192 sums per row rest in words 16..63 of the operand RAM; each is read and written once per pass.
- **Skewed KV buffer.** Unit u (4 bytes) of quarter q of token t lies in RAM (q, (t+u) mod 16) at address t, so both kinds of beat find their 16
  units in 16 different RAMs. Weights use it as a plain 4 KiB buffer.
- **attn_exp**: one multiplier and one classifier for four rows. s is kept as {integer, how many of the 15 constants ceil(4096 log2(1+j/16)) are
  not above the fraction, fraction != 0}; P follows with a few gates. 26 cycles between the last beat of K_n and the first of V_n are filled by K_n+1.
- **attn_norm**: four dividers with ten one-bit stages, 48 words per row, 6,144 cycles per 128 rows, while the other bank runs the next job.
- **attn_seq**: fetches ahead into 8 slots across jobs; a result FIFO place is reserved for every row before the last beat of an output leaves, because
  rows cannot wait. The bank of a job is busy (`x_busy`) from its acceptance until the last read.

## Numbers and their widths
|E4M3| <= 448 = 229,376 x 2^-9. Product < 2^36, y: 32,768 products in 52 bits, score 45 bits, running sum 128 x 16 x 256 x 448 in 47 bits signed,
den 128 x 16 x 256 in 29 bits (P may round up to 256). An assertion stops at more than 128 blocks per job.
**Quotient, proof of 1/2 ulp:** |acc| and den are exact integers; shifted until their top bits are one, a/b lies in (1/2, 2). Each stage keeps
0 <= r < 2b and yields one quotient bit, so after ten stages q = floor(512 a/b). The leading one is bit 9 or 8, seven bits follow as mantissa, then the
rounding bit; "remainder or lower bits not zero" is the exact sticky bit. Hence nearest-even of the exact quotient. No reciprocal, no approximation.

## Interface (rtl/attn/attn_tile.sv; ROWS 128, BANK_LG 7, SLOT_LG 3)
| Port | Meaning |
|---|---|
| cfg_c, cfg_k | s = floor(N c / 2^k) in 2^-12; log2(e)/16 is c = 47274, k = 25; constant while jobs run |
| x_* , x_busy | 64 E4M3 codes for {bank, row, addr}: inputs 64 addr ...; a query is addr 0..3. Never load a busy bank |
| job_* | attention or matrix product, bank, rows 1..128, tag; matrix: first 4 KiB block, beats per output, outputs, partial sums |
| blk_* | per attention job its blocks in order of the index score: 4 KiB address, length 0..16, last |
| kr_*, kd_* | port K of `hbm_ctrl`: 21-bit block address (HA_W = 25, wanted by the system plan: lint clean, not simulated), tag; 256-byte words, no back-pressure, at most 8 blocks asked for |
| y_*, p_* | one port per 64 rows: exact sums, 52 bits in units of 2^-18, {tag, output, row, last}; p takes partial sums in the same order |
| o_* | attention: four BF16 per word, row by row, 48 words per row, {tag, row, word, last} |
Memory: weights output after output, n_in bytes each, from a 4 KiB border on. KV block: 16 tokens x 256 bytes, numbers 0..63 rotary, 64..255 value.

## Numbers (2026-12-25; `export PATH=$S/eda/bin:$PATH BUILD_ROOT=$S/build/attn_h JOBS=1`, synthesis with `FLOW_ROOT=$S/synth_attn`)
**The first table is of 26 December, with the circuits as they are now** (cut into blocks for the layout, commit a8b6a1c): 18 tests of the results, 7 of the speed.

| What | Result | Command |
|---|---|---|
| tile with 8, 16, 32 and 128 rows | 18 of 18 tests at each size | `python tb/attn/run.py tile ROWS=128`; the smaller ones with `ROWS=8`, `ROWS=16 NR=8 YF_LG=4` and `ROWS=32` |
| half the operand RAM, as in the layout, 8 rows | 18 of 18 tests | `... tile ROWS=8 BANK_LG=6` |
| eight result ports, 128 rows | 18 of 18 tests | `... tile ROWS=128 NR=16` |
| speed at 128 rows, full operand RAM | multipliers busy 100.00 % in attention and in the seven matrices of M4; every sum and quotient exact | `python tb/attn/run.py perf ROWS=128` |
| speed at 128 rows, half the operand RAM | the same inside a job. Between two jobs, cycles are lost when attention is one of them: 786 from a matrix product to attention, 20,651 from attention to a matrix product (14,336 of them load its operands, 6,144 give out the quotients). None between two matrix products. Over a layer of M4 at most 0.9 % | `... perf ROWS=128 BANK_LG=6` |

**What limits the tile: its two result ports.** An output keeps its place for 151 cycles while the 64 sums of a port leave one after the other. A product therefore runs at full speed only from 76 beats (4,864 inputs) on; a shorter one waits, at least 75.5 cycles per output. The shortest product of M4 has 80 beats, so M4 loses nothing. V4.1-Flash has shorter ones and falls from 97.8 to 86.5 tokens per second and user (calculated; simulated page by page from 87.6 to 79.8, with four ports 86.6). With `NR=16` there are eight ports and 18.9 cycles per output. The layout of `attn_head` that was accepted on 26 December (commit b243d4a) has the two ports; for eight it has to be made once more.

**The numbers below are of 25 December, before the cut.**
RTL unchanged since 01:06; every simulation is from after that, every synthesis newer than the sources it read. Test files last changed at 04:39 (run.py at 06:57 by another session: it now ends with 1 when a test fails): `projections_7168`, `projection_24576` (01:34, 01:37) and `job_switches` (04:03) at 128 rows are older; repeated with the final files at 8 rows only: same cycles (07:28-07:32).

| What | Result | Command |
|---|---|---|
| tile, 8 rows | 18 of 18 tests | `python tb/attn/run.py tile ROWS=8` |
| half the operand RAM | 18 of 18 tests | `... tile ROWS=8 BANK_LG=6` |
| short result FIFOs; two ports | 18 of 18 tests; 18 of 18 tests | `... tile ROWS=8 NR=8 YF_LG=4`; `... tile ROWS=16 NR=8 YF_LG=4` |
| exponential unit; divider | 4 of 4 tests; 1 of 1 tests | `... exp`; `... norm ROWS=8` |
| reference model against a second one of rational numbers | 0 differences in 111,451 comparisons | `python tb/attn/check_ref.py` |
| planted bugs | 36 of 36 caught | `python tb/attn/mutate.py` -> results/attn_mutants.json |
| small random changes of the RTL, not chosen by hand | 121 of 127 noticed, 6 change no result (below) | `$S/work_attn/auto_mut.py run`, also with `SECOND=1` |
| gates of the row in place of its RTL, 4 rows: after synthesis; after layout | 4 of 4 tests; 4 of 4 tests | `NETLIST=... CELLS=... python tb/attn/run.py tile ROWS=4` |
| attention, 128 rows x 128 blocks | 14,336 cycles per query token, multipliers busy 100.00%, 49,152 quotients exact | `TESTCASE=attention ... perf ROWS=128` |
| the seven matrices of M4, 128 rows, 16 to 40 outputs each | multipliers busy 100.00%, 34,816 sums exact | `TESTCASE=projections_7168`, `projection_5120`, `projection_24576` |
| cycles lost when another kind of job follows | matrix to matrix: 0, matrix to attention: 0, attention to matrix: 0 | `TESTCASE=job_switches ... perf ROWS=128` |
| memory latency hidden at 100 % | 600 cycles in attention, 400 in matrix products (steps of 100) | `TESTCASE=memory_latency ... perf ROWS=8` |

**What the tests missed at first.** Three of the first 35 planted bugs: a load that meets the running sums at the RAM (operands always came row by row; new test `loads_meet_sums`), the reference after an empty start
(changes no result; now the unit test compares the rise itself), a bank freed two cycles early (does no harm; replaced by one freed 47 cycles early). The random changes found one more hole: a job that starts before
its last operand word is written, if this word was held back (second part of `loads_meet_sums`, 36th planted bug), and a unit test that waited for ever on a stuck divider (now limited). Not noticed because no result
changes: reset values of `room`, `q_v` (attn_load) and `m_we` (attn_kvbuf), enable of data registers behind `kd_v`, `q >= 17` in attn_exp (17 has a case of its own), a loop that runs once too far in attn_tile.

| Module (ASAP7 typical, no wires) | um2 | period ps | flip-flops | per tile |
|---|---|---|---|---|
| fp8_row | 3,531.7 | 783.55 | 2,357 | 128 |
| attn_exp | 1,707.6 | 718.52 | 1,922 | 32 |
| attn_gather | 174.3 | 288.96 | 270 | 16 |
| attn_yport | 366.8 | 769.86 | 478 | 2 |
| attn_norm | 2,872.7 | 680.29 | 3,728 | 1 |
| attn_seq | 666.5 | 813.58 | 1,002 | 1 |
| attn_load | 1,935.2 | 680.95 | 2,869 | 1 |
| attn_kvbuf | 4,063.4 | 666.29 | 2,709 | 1 |

`python tb/attn/synth.py` -> results/attn_synth.json. Tile of 128 rows (calculated): 0.520 mm2 logic, 87% of it rows; 16.384 TFLOPS at 1 GHz (a MAC counts as two), 31.5 TFLOPS/mm2 of logic. RAM 17.05 Mbit = 0.73 mm2 at the assumed density, 0.37 mm2 with BANK_LG=6: 13.1 or 18.4 TFLOPS/mm2 in all.
**After place and route** (run of the coordinator on this very RTL, 860 ps asked, clock gates, `$S/pnr10/fp8_row_asap7_860_cg`, read with `LAYOUT=... synth.py --read`): 886.65 ps typical = 1,128 MHz, 1,352.6 ps slow, 634.1 ps fast; 0 rule errors; 3,739 um2 of cells in a core of 5,646 um2. Hold between registers at least 20.2 ps, at the ports -21.0 ps in the slow corner (the script lets inputs change 172 ps after an ideal edge, the clock tree is slower than that). At this density a tile's logic takes 0.78 mm2: 20.9 TFLOPS/mm2. Power with random data 23.11 mW at 860 ps = 0.311 pJ per MAC without RAM and glitches.
A multiplier with its share of the row takes 55.2 um2, in `pe_row_fp4` 32.3 um2 (FP4 x FP4).

Calculated from the measured cycles, per token and layer (results/attn_performance.json): attention 14,336, W_Q 28,672, W_KV 224, index_2048 1,792, index_128 112, W_O 21,504, shared_up_and_gate 8,960, shared_down 4,480. Sum 66,640 for the attention path, 80,080 with the shared expert; a tile reaches 100.00% of its peak over a layer, switches of jobs included, as long as operands and memory words come in time.

| 1,024 tokens per layer within | tiles: attention path / with shared expert | HBM TB/s, each weight read once for 8 tiles |
|---|---|---|
| 20% of 1.94 ms | 175.9 / 211.3 | 2.49 / 2.77 |
| 30% of 1.94 ms | 117.2 / 140.9 | 1.66 / 1.85 |
| 100% of 1.94 ms | 35.2 / 42.3 | 0.5 / 0.55 |

2.5 PFLOPS of FP8 (assumed in `docs/notes/notes_soc_models.md`) are 153 tiles: 120 mm2 of logic at the density of the finished row and 57 mm2 of RAM with BANK_LG=6, 112 mm2 with 7 (7 nm kit, calculated).
**Accuracy** (`python tb/attn/accuracy.py 4` -> results/attn_accuracy.json): |o - ref| / |ref| over a head's 192 outputs, median / largest of 512 heads.

| Scores | tile against float64 with the same E4M3 inputs | against float64 with unrounded inputs |
|---|---|---|
| random scores, standard deviation 1 nat | 1.34% / 1.85% | 3.51% / 4.73% |
| random scores, 2 nats | 1.60% / 3.58% | 5.47% / 16.95% |
| random scores, 4 nats | 1.58% / 4.21% | 8.87% / 28.60% |
| best blocks first (order of the block selection), 1.5 nats | 0.99% / 1.40% | 2.32% / 3.31% |
| flat: all tokens alike | 0.17% / 0.18% | 2.77% / 2.86% |
| one token 25 nats above all others | 0.00% / 0.00% | 2.67% / 2.83% |
| maximum rises slowly, 16 nats over all blocks | 0.42% / 0.49% | 0.91% / 1.12% |
| maximum rises in every block, 0.7 nats each | 0.22% / 0.26% | 0.65% / 0.89% |
| maximum rises 3 nats per block | 0.16% / 0.21% | 1.09% / 1.28% |

## Where this differs from the brief, and why
1. Value pass transposed, running sums in the operand RAM instead of 192 x 47 flip-flops per row (see Architecture). Same cycles, same bits. The 9,024 flip-flops alone would take 2,635 um2, 75% of the present row (calculated, 0.292 um2 each as in the layout).
2. Exact division instead of a reciprocal: smaller error (0.5 ulp by construction) at 6,144 cycles per job, 43 % of the 14,336 it has. Jobs of fewer than 55 blocks wait for the divider.
3. While a row writes its running sums, a load of an operand for this row waits: they share the write port of the RAM (48 of 112 cycles).
4. Matrix products take up to 8,192 inputs in one go, not 7,168: W_O (24,576) then needs three slices, not four.

## Assumptions
- 1 GHz clock; 0.043 um2 per RAM bit (the kit's dummy macros, a lower bound, `docs/npu_hbf_design.md`, section 12).
- The memory delivers the 16 words of a block in order and never more than was asked for, and after a reset nothing that was asked for before it; latency 100-180 cycles in the speed runs.
- Weights and vectors arrive scaled so that E4M3 holds them; the only scale in the tile is c / 2^k. Scores keep 22 bits, +-355 nats; beyond that tokens count as equal. Vectors of length 16 (normalised, 256 numbers) give at most 16 nats times their gains.
- 1,024 tokens per layer and 1.94 ms per layer (brief). Eight tiles (1,024 tokens) take the same weights, so each weight is read once; the network that hands a stream of 64 bytes per cycle to eight tiles lies outside (planned in `soc.md`: copies in the routers), the tile has one memory port.

## Open points
1. **Corner turning, planned as `tile_out` (`docs/design/soc.md` section 9: rounds to 16 bits, double buffer of 64 KiB), not built.** A matrix product gives output after output, each for all 128 tokens. `rtl/vec/norm_rope_q8.sv` wants eight
   numbers of ONE vector per beat. In between: a buffer of 128 tokens x 256 outputs per tile, 1.6 Mbit with the exact 52 bits (twice for non-stop work).
   Attention wants all 128 heads of one token, so the query vectors of the layer (1,024 x 32 KiB = 32 MiB) wait somewhere between W_Q and attention. Calculated.
2. Attention results leave as BF16, token by token, in the order W_O wants them; rounding to E4M3 is the "plain" command of `norm_rope_q8`.
3. Together with `rtl/hbm/hbm_ctrl.sv` the tile was not simulated; port widths and the order of words were compared by reading only.
4. BANK_LG = 6 (half the operand RAM) passes the same tests and costs at most 0.9 % of the time (calculated from the cycles measured between two jobs at 128 rows); the layout uses it, the default of the module is the brief's 7.
5. 1 GHz holds at the typical corner only; at the slow one the finished row needs 1,353 ps (739 MHz). No other module of the tile was placed and routed.
