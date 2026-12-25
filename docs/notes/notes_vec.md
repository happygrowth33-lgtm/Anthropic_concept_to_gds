> **Notes of the designer of this block**, written for the other designers while the work went on. `$S` = their scratch folder, which is not in this repository.

# Block `vec`: the functions between the matrix units (rtl/vec, tb/vec)

State: built, tested, synthesised; no layout yet. S = `$S`; M4 = `$S/research/m4_main/2612.11484.txt` (line numbers of the text file).

## 1. Requirements and where they come from

| # | Requirement | Source |
|---|---|---|
| 1 | SwiGLU between gate/up and down of an expert, FP4 rounding fused with it | M4 sec. 3.3.3 l. 1411-1416; sec. 2.4.2 l. 658-661; vec.md item 1 |
| 2 | FP4 block = 16 x E2M1 and one E4M3 scale, word `{scale, codes}` of 72 bits | `tb/m4.py`; vec.md item 1 |
| 3 | 32 sums of 58 bits (20 fraction bits) per cycle in, one word per cycle out | `rtl/mac_tile_fp4.sv`; vec.md item 1 |
| 4 | RMSNorm per head on queries and the shared key/value vector, gain 1+g ("zero-centered") | M4 l. 358, 374 (eq. 3), 554, 1728; vec.md item 2 |
| 5 | Rotation of the first 64 of 256 (query, key) or 128 (index) numbers, YaRN frequencies, positions to 2^20 | M4 l. 324-329 (eq. 1), 375, 728-734; vec.md item 2 |
| 6 | E4M3 without block scale for q, k, v; block-scaled FP4 for index queries and keys | M4 l. 663-664; vec.md item 2 |
| 7 | Norm, rotation and rounding fused behind the projection; the layer input (7,168) too | M4 l. 1344-1347, 448-453 (eq. 6); vec.md item 2 |
| 8 | Block score = maximum over 16 index heads and the 4 pooled keys of a block | M4 l. 386-391 (eq. 5); vec.md item 3 |
| 9 | First block and local blocks always in; 128 best blocks in falling order; up to 65,536 blocks | M4 l. 394, 893-896, 1306; vec.md item 3 |
| 10 | Key = {order-preserving 16-bit code of the FP16 score, 16-bit block number} | M4 l. 893-896 |
| 11 | Choice by sigmoid + bias, weights = bias-free scores divided by the sum of the four | M4 sec. 2.4.1 l. 584-590 (eq. 9) |
| 12 | For every expert, in flash order, the tokens that want it; passes of 32; experts nobody wants | vec.md item 4 |
| 13 | Errors against float64 known, every rounding defined, second implementation bit-exact | vec.md; `tb/vec/ref.py` |
| 14 | 1 GHz, at least 1.15 GHz after synthesis without wires, no RAM inside hardened modules | common.md rule 3 |

## 2. Architecture

    FP4 tile --32 sums--> swiglu_q4 --72-bit word--> activation RAM of the same tile (down part)
    FP8 tile --8 sums---> norm_rope_q8 --64 bit E4M3--> operand RAMs / KV cache      (position, gains, frequencies)
                                       \-72 bit FP4---> index rows
    index rows --2 x 32 sums--> block_topk --> {score code, block, tokens}, best first --> attention tile
    FP8 tile --8 logits--> router_top4 --(token, slot, expert, weight)--> expert_lists --> token side of the expert tiles

All pipelines run freely; a word enters only when its place at the end is reserved (`vec_queue`), so there are no stall wires and every
`ready` comes from a register. Memories sit outside the hardened modules (`norm_rope_unit`, `router_unit` add them).

- **swiglu_q4** (17 cycles): sums to BF16; SiLU = x * sigmoid(x) with a table of 12 x 8 lines; exact product; quantiser without division (borders of the scales are six
  times the midpoints of E4M3, borders of the codes are small multiples of the scale). *Order inside a group*: lane p carries gate rows 4p..4p+3, then the up rows of the
  same indices. Nothing is stored; a group of 32 sums is one block of 16 products. In flash the rows of the two matrices alternate in fours:
  `ref.join_gate_up(gate, up)` before `m4.pack_groups()`.
- **norm_rope_q8**: a vector waits in a buffer while its squares are summed (12-bit numbers, block exponent), then 1/sqrt from a table of 2 x 32 lines, gain (FP16, already
  times sqrt(d)), rotation of pairs (0,1), (2,3) ..., one rounding. Angles: position x frequency (36 bits, fractions of a turn), quarter wave from a table of 64 lines.
  Commands describe runs of vectors with the same position; "plain" commands only round (BF16 attention results).
- **block_topk**: maxima on the exact sums, FP16 rounding of the winner, sorted list in a chain of rows of 16 cells: a full row hands its smallest key to the next one a cycle
  later, so a key meets 16 cells per cycle however long the list is. The list of one query leaves while the next one builds up.
- **router_top4**: eight logits per cycle, best four of a beat by rank, merge with the best four so far, serial sum and long division (45 cycles per token).
- **expert_lists**: chains in RAM, two banks (one fills, one is read), a pass has at most ROWS tokens, one beat "nobody" for an unwanted expert.
- Settings (`cfg_*`) are constants while anything is under way; every rule of the ports has an assertion (`--assert`). A size that a module cannot have stops the build.

## 3. Interfaces (details in the module headers)

- `swiglu_q4`: `y_valid/ready, y_side, y_data[4][8][58]` in; `x_valid/ready, x_side, x_data[72]` out; `cfg_exp_i/o` shift the binary point.
- `norm_rope_unit`: command `{tag, beats-1, vectors-1, bf16, plain, rope, position, e4m3, fp4, first gain word, gain_same, d*eps}`; `x_data[8][52]` (18 fraction bits, or BF16 in
  the low bits, never NaN or infinity); E4M3 stream `y8_*` (8 numbers) and FP4 stream `y4_*` (block of 16) with tag and last; load ports for gains (8 FP16 per word) and frequencies (2 x 36 bit).
- `block_topk`: per query token `{tag, own block, tokens in it, local blocks}`; two score ports, each 8 blocks x 4 windows per beat, 8 heads after another;
  out `{tag, score code, block, tokens, last}`.
- `router_unit`: `l_data[8][52]`, `l_last` ends a batch; biases 24 bit with 22 fraction bits; out per beat `{expert, none, row, token, weight, last, more, end}`; `cfg_first/last` = experts of the stack.
- Software: `tb/vec/ref.py` (`swiglu`, `norm_rope`, `angles`, `topk`, `route`, `expert_lists`, `fp4_block`, `to_e4m3`, `score16`, ...).

## 4. Measured numbers

Tools: `export PATH=$S/eda/bin:$PATH JOBS=1 BUILD_ROOT=$S/build/vec`. Results in `results/vec_*.json`.

**Accuracy** (`python tb/vec/accuracy.py` -> `vec_accuracy.json`; `ref.py` against float64; ulp = last place of the output format)

| Unit | Largest error | Typical | Note |
|---|---|---|---|
| SiLU, all BF16 inputs | 0.584 ulp | mean 0.020 ulp | 99.85 % as rounded; rises and falls only where the exact curve does |
| sigmoid(-abs(x)), all 12-bit inputs below 128 | 2^-9.85 of its value | rms 2^-13.6 | absolute, as the router uses it: 2^-12.63; never puts two logits in the wrong order |
| 1/sqrt / cosine, sine | 2^-12.99 of its value / 2^-11.8 | rms 2^-14.7 / 2^-13.3 | 2^-11.66 with positions to 2^20 |
| SwiGLU product before rounding to FP4 | 6.4 BF16 ulp (large negative gates) | mean 0.47 | FP4 code = nearest for the given scale: always; scale = nearest to max/6: always |
| SwiGLU codes against float64 | - | 99.46 % equal | 93.0 % of the blocks equal in all 16 codes and the scale |
| E4M3 out, not rotated | 0.504 ulp | mean 0.25 | 99.89-99.91 % as rounded (0.5 / 0.25 is a perfect rounding) |
| the same for vectors of any size and shape | 0.514 ulp | mean 0.12-0.25 | BF16 from 2^-118 to 2^124, sums from 2^-16 to 2^30, one dominant number, numbers near sqrt(eps) |
| E4M3 out, rotated | 0.751 ulp (0.506 of the length of the pair) | mean 0.25 | 99.55 % as rounded |
| FP4 out of the norm | - | 99.95-99.96 % of the codes equal | scales 99.85-99.89 % equal |
| block score FP16 | 0.5 ulp | mean 0.25 | exact rounding; of 128 blocks 0.18 on average differ from an exact sort (equal FP16 scores) |
| router | gate 0.519 BF16 ulp | mean 0.251 | the same four experts as float64 for 99.9 % of 4,000 tokens |

**Speed** (`python tb/vec/all.py` -> `vec_swiglu/norm/topk/topk_full/router.json`, measured; the last column is calculated by `performance.py` -> `vec_performance.json`:
one layer = 96 experts per stack x 20.16 us = 1,935 us, 1,024 tokens, four stacks, 1 GHz, the unit may use the whole layer)

| Unit | Measured | Units per HBF stack |
|---|---|---|
| swiglu_q4 | 1 word per cycle, 19 cycles through; 320 cycles per token and expert | 0.17 by rate; 16 placed (one per channel, the sums cannot wait), each busy 1.1 % |
| norm_rope_q8 | 8.0 numbers per cycle for all kinds of vectors; 7,088 cycles per token | 0.94 (1.34 if it also rounds the attention results) |
| block_topk | 1 block per cycle from 1,024 blocks on (0.998 with 128 blocks, 0.967 with 16: a finished list has to leave before the next one closes); 65,536 blocks in 65,536 cycles, last block of the list 151 cycles after the last score | 0.95 at 114K tokens of context, 2.4 at 294K, 8.7 at 1M |
| router_top4 + expert_lists | 48.0 cycles per token; first list beat 81 cycles after the last logit of a batch | 0.01 by rate; one router per package, one list unit per stack |

If a unit may only use 20 % of a layer, multiply by five.

**Synthesis** (`FLOW_ROOT=$S/synth_vec python tb/vec/synth.py` -> `vec_synth.json`, `--read` for runs that exist: it elaborates the RTL again and
refuses a run of another design; ASAP7 typical corner, 1000 ps asked, ports at 20 % of the cycle, no wires, no RAM; full sizes)

| Module | Area um2 | Shortest period ps | Flip-flops |
|---|---|---|---|
| swiglu_q4 | 14,662 | 835.5 | 15,319 |
| norm_rope_q8 | 11,185 | 850.0 | 11,683 |
| block_topk (K = 128) | 10,155 | 759.0 | 11,449 |
| router_top4 (384 experts) | 5,573 | 801.3 | 6,155 |
| expert_lists | 261 | 499.4 | 367 |

Goal: at most 870 ps (1.15 GHz). No unit has a path from an input port to an output port (counted by the timing tool). The first version of block_topk, one row of 128 cells, looked
fine with 16 and 32 cells (712 and 765 ps) but needed 1,221 ps in full length; it is now a chain of rows of 16 cells.
RAM bits outside the modules (calculated from the wrappers): norm_rope_unit 696,448 (gains 524,288, buffer 163,840, angles 7,168, frequencies 1,152); lists 265,216 per stack;
biases 12,288 per package.

**Tests** `python tb/vec/all.py` (about 10 minutes, far more on a loaded machine) -> `vec_tests.json`: 95 of 95 passed in 15 configurations; results are compared bit by bit with `ref.py`, which follows the rounding rules in
the module headers with its own arithmetic and shares only the table generator with the RTL. One size of every unit has all widths and queues
different from the default. `python tb/vec/check_ref.py` -> `vec_ref.json` compares the definitions in `ref.py` (roundings, ties, limits, scales, order) with exact fractions: 0 of
101,837 differ. It was added after a fault that the benches could not see: `ref.deps_code`, the host's code for d*eps, lost eps; copies of `ref.py` made before 05:29 UTC, 25 Dec have it. `expert` runs whole experts through the real FP4 tile and swiglu_q4 and back into the tile.
**Planted bugs** `python tb/vec/mutate.py` (15 minutes, hours on a busy machine; `ONLY=` and `PICK=` choose) -> `vec_bugs.json`: 46 bugs, one at a time, all caught. In an earlier run
one was missed ("angles used before they are there"): the wait it removed could never matter, so the logic was taken out and an assertion states the fact. 19 rules of the ports
broken in the bench: the assertion for the rule fires every time. 10 sizes that a module cannot have: the build stops ("size not supported"). The full run was at 04:05 UTC, 25 Dec;
later only an assertion in `swiglu_q4.sv`, a comment in `rope_angles.sv` and `ref.deps_code` changed, and what they touch was repeated ("runs" in the file).
**Netlists** `FLOW_ROOT=$S/synth_vec tb/vec/gates.sh <module>`, then `GATES=<file it prints> SIM_OPT=-O0 python tb/vec/run.py <kind>`: 27 of 27 tests passed bit by bit on the full-size
netlists of all five modules (`vec_gates.json`, collected from the logs); left out: the query over 65,536 blocks. These runs are older than the last changes of the files (size checks,
assertions, bench sizes, `ref.deps_code`); `synth.py --read` shows that the final RTL elaborates to the very design that was synthesised.

## 5. Assumptions

- Scale rule of an FP4 block: the E4M3 number nearest to max/6 (the report does not say how it chooses scales). E2M1 codes and E4M3 scales as in `tb/m4.py`.
- Rotation pairs are neighbours (0,1), (2,3) ...; the other convention (i, i+32) is a permutation of the projection's rows. Base, YaRN ramp, eps, number of local blocks: not
  in the report, all are configuration. The host stores gains as (1+g)*sqrt(d) in FP16 and d*eps as a 16-bit code (`ref.deps_code`).
- The heads of a layer share one set of 256 gains (the report says only "per-head", l. 554): 2,784 words of 8 gains per layer fit the gain memory of 4,096. With own
  gains for each of the 128 heads it would be 7,088: GAW = 13.
- Every token passes three layer-input norms (attention, index of a later layer, experts) in the performance figures.
- Of equal router sums the lower expert number wins; of equal block scores the later block. gamma of eq. 9 is applied where the expert results are added.
- Accuracy is measured with normal random numbers; the released reports give no statistics of real activations.

## 6. Open points

- The FP8 tile delivers its sums output by output, norm and router want token by token: a transposition buffer is needed between them. Nobody has it in a brief.
- Pooling of four index keys (eq. 4, l. 377-382) lies between rotation and FP4 rounding and is not built. Idea, not tried: the attention tile with the pooling query as query, a list of
  4 tokens and [k, k] as stored vector gives the weighted mean in BF16; a "plain" command of norm_rope_q8 then rounds it to FP4.
- Index scoring needs FP4 rows that deliver 8 blocks x 4 windows x 2 heads per cycle (8,192 multipliers per top-k unit); nobody has this in a brief.
- Visual tokens choose experts block by block (eq. 10, l. 636-648): not built.
- DeepSeek-V4.1-Flash (not in the brief) wants six choices per token and one power-of-two scale per 32 numbers: the router is fixed to four choices, and
  swiglu_q4 gives every word of 16 numbers its own E4M3 scale. The second needs the maximum over two words before the first one can leave.
- Shared-expert SwiGLU to E4M3 (FP8 scope, l. 659-660) is not built; the four dense layers (l. 1714) would need it, too.
- `expert_lists` covers the same ground as `eng_lists` of the expert engine: one of the two should go.
- Layout, wires, power, slow and fast corner: not looked at.
