# One flash channel with both dies and the HBM4 model, with the shapes of the real models

One of the 64 channels of the package at the size of the product: the circuits of the compute die and of the HBF base die, joined through a model of the PHYs, the HBM4 controller with the timing
model of HBM4, 128 flash planes as a model. The load is that of whole expert layers of MiniMax M4 and DeepSeek-V4.1-Flash for 128 requests: real shapes, real number of tokens and choices, the
pauses of attention, its reads from the same HBM. Files: `tb/perf/`; results: `results/perf_channel.json` (measured), `results/perf_compare.json` (beside the calculated values).

## Results

| Run | Model, experts (pinned) | Borders, window | Pause, us | Layer, us: measured | channel model | with 219.4 GB/s on the link | step model | Useful GB/s: measured | channel model | with 219.4 GB/s |
|---|---|---|---|---|---|---|---|---|---|---|
| v96 | v41f, 96 (0) | 1, 667 us | 376.1 | 667.0 | 691.8 (-3.6 %) | 653.0 (+2.1 %) | 692.9 (-3.7 %) | 169.1 | 163.7 (+3.3 %) | 173.4 (-2.5 %) |
| v24 | v41f, 24 (0) | 1, 175 us | 90.6 | 175.2 | 167.1 (+4.9 %) | 162.8 (+7.6 %) | 173.2 (+1.1 %) | 161.0 | 169.5 (-5.0 %) | 173.9 (-7.4 %) |
| v24_3us | v41f, 24 (0) | 2, 409 us | 102.5 | 204.7 | 187.3 (+9.3 %) | 187.3 (+9.3 %) | - | 137.8 | 151.2 (-8.8 %) | 151.2 (-8.8 %) |
| v24_default | v41f, 24 (0) | 1, 201 us | 90.6 | 201.2 | 167.1 (+20.4 %) | 162.8 (+23.5 %) | 173.2 (+16.1 %) | 140.2 | 169.5 (-17.3 %) | 173.9 (-19.4 %) |
| v24_order | v41f, 24 (0) | 6, 1246 us | 123.2 | 207.7 | 199.7 (+4.0 %) | 195.5 (+6.2 %) | 205.9 (+0.9 %) | 135.8 | 141.8 (-4.2 %) | 144.8 (-6.2 %) |
| v24_shift1 | v41f, 24 (0) | 2, 368 us | 90.6 | 183.9 | 167.1 (+10.1 %) | 162.8 (+12.9 %) | - | 153.3 | 169.5 (-9.5 %) | 173.9 (-11.8 %) |
| v22_pins | v41f, 22 (8) | 1, 189 us | 75.0 | 188.9 | 168.5 (+12.1 %) | 171.5 (+10.2 %) | - | 87.1 | 98.0 (-11.2 %) | 96.3 (-9.6 %) |
| m96 | m4, 96 (0) | 1, 2003 us | 941.4 | 2002.9 | 1941.5 (+3.2 %) | 1859.2 (+7.7 %) | 1947.1 (+2.9 %) | 185.5 | 192.0 (-3.4 %) | 200.5 (-7.5 %) |
| m96_spaces | m4, 96 (0) | 1, 1904 us | 941.4 | 1903.5 | 1941.5 (-2.0 %) | 1859.2 (+2.4 %) | 1947.1 (-2.2 %) | 195.2 | 192.0 (+1.7 %) | 200.5 (-2.6 %) |
| m24 | m4, 24 (0) | 1, 548 us | 232.3 | 547.8 | 485.4 (+12.9 %) | 470.8 (+16.4 %) | 486.8 (+12.5 %) | 169.6 | 192.0 (-11.7 %) | 198.0 (-14.3 %) |
| m24_live2 | m4, 24 (0) | 1, 516 us | 232.3 | 516.0 | 485.4 (+6.3 %) | 470.8 (+9.6 %) | 486.8 (+6.0 %) | 180.0 | 192.0 (-6.2 %) | 198.0 (-9.1 %) |
| m11_pins | m4, 11 (1) | 1, 268 us | 88.0 | 268.1 | 211.9 (+26.5 %) | 211.6 (+26.7 %) | - | 144.4 | 183.2 (-21.2 %) | 183.5 (-21.3 %) |

`v96` and `m96` are whole layers of 96 experts, the number that a stack has to read per layer. `v96` runs from border to border. `m96` is one layer from the
start of its pause, with an empty ring, to its last sum while the words of the next one already come; a first layer takes nearly the same as a later one (`v96`: 666.3 and 667.0 us, `m24`: 542.4 and 547.8 us).
The other runs have 24, 22 or 11 experts, with pause, attention and ring in proportion.
`_order`: seven layers with the pauses of a real step. `_spaces`, `_live2`, `_default`: other splits of the activation RAMs (point 3 below). `_shift1`: one page in 1,000 has to be read twice. `_3us`: 3 us per page instead of 2. `_pins`: some experts stay in HBM.
"Channel model" is `model/channel.c`, "step model" is `model/step`; both count 192 GB/s for the link, the rate of the specification. The circuits of the link carry 219.4 GB/s, so the channel model
is there a second time with that rate.

**Second engineer, 26 December, 16:20 UTC:** the full layer of V4.1-Flash is the same to the cycle in a build of their own (666,951 cycles, 50,080 lines of sums), and so are the 169.1 GB/s from their own count. **How to read the table:** the pause
is an input from the step model and stands on both sides of the comparison, and the models count 192 GB/s for a link that carries 219.4 in the circuits. Behind the pause and with the same link rate the circuits need longer with both models: V4.1-Flash 290.8 us
against 276.9 calculated (+5.0 %, the whole layer +2.1 %), M4 1,061.5 against 917.8 (+15.7 %, +7.7 %). So the "3.7 % shorter" below is the faster link and nothing else. With 8-bit activations one expert of V4.1-Flash in ten gets more than 16 tokens and needs a
second pass; there was none in these runs.

**DeepSeek-V4.1-Flash meets its calculated time, MiniMax M4 does not with today's settings.**

- **V4.1-Flash, all 96 experts:** 667.0 us from border to border, 169.1 GB/s of useful weights in the channel, 2.71 TB/s for a stack of 16 such channels. Calculated: 691.8 us
  (channel model) and 692.9 us (step model), so the measured layer is 3.7 % shorter. With the measured layers in the step of 40 layers: 30.77 ms instead of 31.76 ms.
- **M4, all 96 experts:** 2002.9 us, 185.5 GB/s, 2.97 TB/s for a stack. Calculated: 1941.5 us and 1947.1 us, so the measured layer is 2.9 % longer. The reason is a setting (point 3
  below). With two input spaces of each kind for tile B the same layer takes 1903.5 us, 195.2 GB/s.
- **Second reads:** with 1 page in 1,000 read twice the layers of `v24` take 5.0 % longer (183.9 instead of 175.2 us; 12 second reads in 13,676 pages, 1.5 us for each). A small number of
  events, and one channel only: in a stack every channel waits for the slowest one.
- **3 us per page instead of 2:** 204.7 us, 16.8 % longer, 137.8 GB/s. 128 planes then give less than the link can carry.
- **Pinned experts:** 8 of 22 (V4.1-Flash) take 188.9 us against 168.5 calculated, 1 of 11 (M4) 268.1 us against 211.9.
  Tile B reads the pinned experts, too. In `v22_pins` it has 16 experts to do and tile A 6, in `m11_pins` 7 and 4, so the last sum comes 66 and 72 us after the last word
  from the flash: a ring of half a layer, as in these two runs, is too large when experts are pinned. With so few experts the start of a layer and one expert more or less at a tile weigh much; M4 has
  today's split of the RAMs here. The channel model puts the best ring for `v22_pins` at 0.15 to 0.25 of what a layer reads from the flash, for a layer of 143 us; not tried in the circuits.
- **Right results:** every 64-byte word that left the link was compared with the contents of the flash, no wrong one; no timing rule of HBM4 was broken; the sums that were compared bit for bit
  (1,555,936 in the runs of the table) are all right. For `v96` and `m24` these are all sums of two whole layers, for `m96` and `m96_spaces` all sums of the layer; for the other runs all or a sample of 16 tokens per layer.

**Why the calculated times are not met exactly**

1. **The link is faster than the models say:** 219.4 GB/s instead of 192. That makes the full layer of V4.1-Flash shorter than calculated. HBM and the ring keep the gain small: during the pause the ring takes only
   what HBM leaves beside attention (156 GB/s beside 78), and when it is full the flash stands still.
2. **The models leave out the start of a layer.** The parts come in the order gate+up of expert e+1, down of expert e. When the choices come, the ring is full and the stream stands inside the gate+up part of some
   expert. The rest of this part and the down part behind it still have to go through the ring. It gets room only as fast as tile B reads, 0.43 words per cycle, because HBM then serves both; and for 7 to 8 us it gets
   none, because tile B reads a down part that lies behind words that are still needed. Tile A has nothing to do meanwhile: 9 to 16 us with V4.1-Flash, 41 to 46 us with M4, whose parts are three times as long. Of a
   layer of 96 experts that is 2 %, of one with 24 experts 6 to 8 %, so the small runs look slower than the full layer. The package simulation has this rule since these runs showed it.
3. **Tile B needs 21.5 us for an expert of M4, not 19.4.** Reading it from HBM takes 19.4 us (200 GB/s). Then about 2 us pass without a word, because the inputs of the next expert are copied only when the last down word of
   the old one is through: a lot in the background opens only if there is a free space for its gate+up inputs **and** one for its down inputs (`rtl/engine/eng_maker.sv`, `f_open`), and the setting for M4 has one of each.
   V4.1-Flash has three down spaces and no such gap (5.88 us measured, 5.88 us of pure reading). M4 uses 544 of the 1,024 lines of the activation RAM; with two of each for tile B it needs 736. No circuit changes:
   `cfg_smask`, `cfg_qmask`, `cfg_sa`, `cfg_qa`. `m96_spaces` is the same run with this setting from the end of the pause on: tile B then needs 19.5 us for an expert.
   **This split alone is not the one to take.** Here the other 15 channels are exactly in step with the simulated one. In a package they are not, and then one space for gate+up inputs at tile A is too few as well: the
   package simulation gets 2,195 us per layer with today's registers, 3,543 with only tile B's spaces doubled, 1,999 with two gate+up spaces at tile A, too, and `cfg_lead` 2 (`SPACES=2,3,2,2 LEAD=2`, 848 lines). With
   these registers the first layer of `m24` takes 516.0 us in the circuits of this bench instead of 542.4 us.
   The generator of the step tables (`tools/soc/mktable.py`, `constants`; not on the main branch yet, branch `work/cpu-mesh-dma`) gives **every** model today's split of M4, because no model file has the section `[engine]` that it reads. For V4.1-Flash this costs more:
   `v24_default` takes 201.2 us for a layer instead of 174.5 us, the first layer of `v24`. The section to add in `studies/soc_arch/models/`: `live = [2, 3]`, `back = [2, 3]`, `lead = 2` for V4.1-Flash and
   `live = [2, 3]`, `back = [2, 2]`, `lead = 2` for M4; the generator then writes the registers of `v24` and of `m24_live2`.
4. **So the ring is too large for M4.** The step model fills it to 0.488 of a layer, as if tile B took the words at 200 GB/s without a gap and the link brought 192. In the circuits tile B is the last to finish: the last
   sum comes 168 us after the last word from the flash (76 us with the better setting). A smaller ring lets both tiles end together. `ring_calc.py`
   (rates of these runs, within 1.3 % of the four runs of M4) puts the best ring at 0.44 of a layer with today's setting and at 0.475 with two spaces, for a layer of 1,900 and 1,860 us. This was not tried in the circuits.

## The bench

| Part | What it is |
|---|---|
| compute die | `npu_disp`, `npu_flash_end`, `npu_strip`: dispatcher, link end with the four readers, strip with staging, two FP4 tiles of 32 rows, SwiGLU, sums. Size of the product |
| HBM | `rtl/hbm` (controller) + `tb/hbm/hbm4_*` (eight pseudo-channels at 9,375 Mb/s, every timing rule checked), with the reads of attention beside the ring |
| PHYs | `phy_two`: 256 bytes per direction and cycle at most, 8 cycles on the way |
| base die | `hbf_base_die_ch`: adapter, link end, complete flash channel (start, tables, address map, reads, error correction, registers) |
| core dies | `nand_full`: 128 planes, 1,024 pages per block, 2 us per page (3 us in the runs `_3us`), 75 us per program; 2 GiB of the channel's 32 GiB |

One cycle = 1 ns. The host opens the channel through the sideband as the firmware does and waits until the base die has saved its tables.

**Two blocks of arithmetic are programs** (with the circuits a build and every run would take several times as long): the rows of the FP4 tile (`tile/tile_fast.sv`; compared with the
circuit in every cycle over 154,521 cycles, 8 rows, no difference) and the decoder of the error correction (`tb/hbf/bch_dec_sw.sv`, same latency). `TILE=rtl` and `DEC=rtl` put the
circuits back; no run was made with them.

**Not circuits:** the attention part (a pause, then the choices; what it reads from this HBM port is really read), the activation store and the numbers in it, the store of the sums of the
down matrices (a RAM), the 15 other channels of the stack (their words of the down inputs come at the times at which this channel makes its own, with numbers from a function), and what
`hbf_rst` and `hbf_aon` do at the first start.

**Not the real weights.** The 1.5 TB of the models are not here. The flash holds random numbers that are a function of the address, in the sizes and the order of the real layout. Nothing on this
page depends on their values; what does depend on the models are the sizes, the number of tokens and choices, and the pauses.

**V4.1-Flash with FP4 inputs.** Its model file has 8-bit activations for the experts. The tile of today takes 4-bit ones, so these runs have 4 bits, and the step model beside them, too.

**Load:** 128 requests; shapes, choices per token and tokens per request from `model/step/models/*.toml` (M4: 7168 x 5120, a scale per 16, 4 choices, 1,024 tokens per layer; V4.1-Flash: 5120 x 2304,
a scale per 32, 6 choices, 768 tokens). Every token draws its experts among all 384 of the layer without repetition, all equally likely; those of this stack count. The pause before every layer,
the bytes that attention reads from this HBM port in it and the size of the ring come from the step model (`model/step`, 114,400 tokens of context). With fewer experts than 96, pause, bytes and
ring shrink with them.

**Checks in every run:** every 64-byte word at the link end of the compute die against the contents of the flash; every word that attention reads; every timing rule of HBM4; number,
order and end marks of all sums; and for a sample of tokens of every layer the sums bit for bit against a reference in Python (`ref_perf.py`) that knows only the definition.

**Two files are changed for the bench at build time** (`run.py`, `CHANGED`), `rtl/` stays as it is: the core-die model gets contents that are random *and* a function of the address, and
`hbf_boot_tab` takes the blocks for written after a start without saved tables, as it would find them in saved ones. Without the second change the base die answers every read with "erased",
which is right for it: nobody has written the block.

**How the runs were made.** One start of both dies takes 218 s of a processor at this size, so the runs are copies of one simulation that waits with an open channel and saved tables (`fork`; `OF=` in
`run.py` does the same for runs that share their first layer). The simulator was built before the last change of `perf_hbm.sv` (the number of blocks of attention behind one port, 2^18 to 2^17, because
the memory ends at 4.5 GiB); the copies had this one constant changed in memory. Everything else is what the files here say: they were translated
to C++ again at the end, and of 200 files 199 are the same (but for line numbers in messages) and one differs in this constant only. The machine was restarted while `v96` and `v24_3us` were running:

- `v96` stopped in its third layer, with 91 % of the words taken. Layer 1, from border to border, is the measured one. **All** sums of the layers 0 and 1 were compared afterwards from the file, not only a sample.
  Its last line was written at 13:45:58 UTC, while the machine was on its way down; the simulation went on for three more minutes, and nothing in its files points to a fault. The run was not repeated.
- `v24_3us` had finished its layers, but its own check failed: a second run beside it had just written its choices into the file that both used. The sums were compared afterwards with the gates that the
  circuits had really been given. Every run now writes this file itself before it reads it (`test_perf.py`, `choose`).

`m24` was ended after two layers to make room for `m96`; its sums, and those of `m96` and `m96_spaces`, were all compared afterwards, too. `m96_spaces` is a copy of `m96`, made 3 us before the first choice, with another split of the activation RAMs.

## Where the cycles go

Share of the cycles in which the strip took a word from the link, and why it did not take one in the others:

| Run | Word taken | link | page late | nothing ordered | ring full | ring full more | tile | hbm | hbm old | change | last sum after the last word, us |
|---|---|---|---|---|---|---|---|---|---|---|---|
| v96 | 66.3 % | 5.29 | 0.00 | 0.00 | 9.07 | 0.00 | 0.26 | 18.66 | 0.00 | 0.43 | 5.3 to 5.3 |
| v24 | 63.3 % | 4.12 | 0.00 | 0.00 | 11.40 | 0.00 | 0.24 | 18.74 | 1.76 | 0.42 | 6.3 to 6.3 |
| v24_3us | 50.7 % | 15.01 | 1.33 | 0.00 | 16.19 | 0.00 | 0.18 | 11.75 | 0.00 | 0.33 | 2.0 to 18.3 |
| v24_default | 60.0 % | 3.79 | 0.95 | 0.00 | 6.88 | 0.00 | 0.21 | 17.96 | 9.71 | 0.40 | 31.8 to 31.8 |
| v24_order | 53.2 % | 3.48 | 0.00 | 0.00 | 28.60 | 0.00 | 0.20 | 12.63 | 1.54 | 0.35 | 5.8 to 8.8 |
| v24_shift1 | 59.9 % | 9.90 | 3.81 | 0.00 | 8.10 | 0.00 | 0.23 | 17.65 | 0.00 | 0.40 | 1.9 to 2.7 |
| v22_pins | 34.3 % | 1.64 | 0.00 | 0.00 | 17.55 | 0.00 | 0.11 | 12.98 | 33.21 | 0.24 | 66.2 to 66.2 |
| m96 | 73.7 % | 5.79 | 0.10 | 0.00 | 5.65 | 0.00 | 0.16 | 7.37 | 7.01 | 0.26 | 168.0 to 168.0 |
| m96_spaces | 76.6 % | 6.10 | 0.10 | 0.00 | 5.51 | 0.00 | 0.16 | 7.59 | 3.60 | 0.27 | 76.5 to 76.5 |
| m24 | 66.8 % | 4.65 | 0.00 | 0.00 | 10.82 | 0.00 | 0.13 | 7.36 | 9.95 | 0.24 | 69.3 to 69.3 |
| m24_live2 | 70.9 % | 5.05 | 0.37 | 0.00 | 7.36 | 0.00 | 0.14 | 7.94 | 7.98 | 0.25 | 44.2 to 44.2 |
| m11_pins | 56.2 % | 2.80 | 0.00 | 0.00 | 10.48 | 0.00 | 0.10 | 7.73 | 22.51 | 0.21 | 71.6 to 71.6 |

`link`: no word there. `page late`: the reader waited for a page of the flash. `ring full`: the ring in HBM had no room, so the stream stood still. `hbm`: the controller did not take the word yet, attention was
being served. `hbm old`: HBM still wrote or read words of the layer before. `tile`: no room in the staging memory of tile A. `change`: change from one part of an expert to the next.
There is never a cycle without an order for the readers, and never one in which the words of a wrong layer arrive.

| Run | Staged: measured | channel model | Ring at its fullest, layers: measured | channel model | of its size | Into the ring, GB/s | Out of HBM | Attention in the pause | Writes waiting | Reads waiting | Block of attention, ns |
|---|---|---|---|---|---|---|---|---|---|---|---|
| v96 | 0.477 | 0.469 | 0.464 | 0.462 | 100 % | 81.0 | 81.0 | 77.6 | 18.91 % | 9.65 % | 243 |
| v24 | 0.500 | 0.488 | 0.464 | 0.462 | 100 % | 81.0 | 80.5 | 80.7 | 18.96 % | 11.22 % | 260 |
| v24_3us | 0.522 | 0.488 | 0.464 | 0.462 | 100 % | 67.8 | 68.9 | 71.2 | 12.05 % | 9.57 % | 217 |
| v24_default | 0.542 | 0.488 | 0.464 | 0.462 | 100 % | 83.3 | 70.5 | 80.7 | 18.34 % | 7.61 % | 256 |
| v24_order | 0.498 | 0.488 | 0.464 | 0.462 | 100 % | 67.8 | 67.9 | 68.7 | 12.82 % | 9.40 % | 196 |
| v24_shift1 | 0.496 | 0.488 | 0.464 | 0.462 | 100 % | 76.1 | 76.7 | 80.6 | 17.91 % | 10.69 % | 256 |
| v22_pins | 0.571 | 0.545 | 0.499 | 0.497 | 100 % | 50.1 | 99.5 | 89.4 | 13.28 % | 15.57 % | 237 |
| m96 | 0.505 | 0.490 | 0.488 | 0.486 | 100 % | 95.2 | 92.8 | 35.6 | 7.62 % | 10.25 % | 348 |
| m96_spaces | 0.499 | 0.490 | 0.488 | 0.486 | 100 % | 98.0 | 97.6 | 35.6 | 7.78 % | 11.70 % | 348 |
| m24 | 0.543 | 0.500 | 0.488 | 0.485 | 100 % | 92.9 | 91.9 | 36.1 | 7.64 % | 13.05 % | 359 |
| m24_live2 | 0.542 | 0.500 | 0.488 | 0.485 | 100 % | 98.3 | 97.5 | 36.1 | 8.20 % | 14.87 % | 373 |
| m11_pins | 0.595 | 0.500 | 0.500 | 0.466 | 100 % | 85.6 | 101.1 | 43.7 | 8.03 % | 17.64 % | 226 |

Start and end of the layers:

| Run, layer | Pause, us | Choices | Last choice to the first words from the ring at tile B, us | to the first words from the link at tile A | Last word from the flash to the last sum |
|---|---|---|---|---|---|
| m11_pins, 1 | 88.0 | 4.1 | 3.2 | 27.8 | 71.6 |
| m24, 1 | 232.3 | 4.1 | 2.8 | 45.8 | 69.3 |
| m24_live2, 0 | 232.3 | 4.1 | 3.5 | 37.3 | 44.2 |
| m96, 0 | 941.4 | 4.1 | 3.0 | 40.9 | 168.0 |
| m96_spaces, 0 | 941.4 | 4.1 | 3.0 | 32.7 | 76.5 |
| v22_pins, 1 | 75.0 | 4.6 | 4.3 | 11.5 | 66.2 |
| v24, 1 | 90.6 | 4.6 | 3.0 | 10.2 | 6.3 |
| v24_3us, 1 | 102.5 | 4.6 | 3.3 | 9.4 | 2.0 |
| v24_3us, 2 | 102.5 | 4.6 | 3.8 | 10.0 | 18.3 |
| v24_default, 0 | 90.6 | 4.6 | 2.3 | 8.5 | 31.8 |
| v24_order, 1 | 76.8 | 4.6 | 3.5 | 9.6 | 5.8 |
| v24_order, 2 | 134.8 | 4.6 | 4.1 | 10.2 | 7.4 |
| v24_order, 3 | 90.6 | 4.6 | 3.0 | 10.1 | 6.7 |
| v24_order, 4 | 181.1 | 4.6 | 3.3 | 9.4 | 7.5 |
| v24_order, 5 | 90.6 | 4.6 | 2.4 | 9.6 | 8.8 |
| v24_order, 6 | 165.5 | 4.6 | 4.0 | 11.2 | 8.2 |
| v24_shift1, 1 | 90.6 | 4.6 | 3.0 | 10.2 | 1.9 |
| v24_shift1, 2 | 90.6 | 4.6 | 4.0 | 10.1 | 2.7 |
| v96, 1 | 376.1 | 4.6 | 3.9 | 16.2 | 5.3 |

## Every layer beside the layer of the step

| Run | Model, kind of layer | Experts | Layer, us: measured | step model | difference, us |
|---|---|---|---|---|---|
| v96, layer 1 | v41f, reuse | 96 | 667.0 | 692.9 | -25.9 |
| v24, layer 1 | v41f, reuse | 24 | 175.2 | 173.2 | +2.0 |
| v24_order, layer 1 | v41f, window | 24 | 160.6 | 160.2 | +0.3 |
| v24_order, layer 2 | v41f, own2 | 24 | 220.4 | 217.2 | +3.1 |
| v24_order, layer 3 | v41f, reuse | 24 | 174.4 | 173.2 | +1.1 |
| v24_order, layer 4 | v41f, own1 | 24 | 265.5 | 263.7 | +1.8 |
| v24_order, layer 5 | v41f, reuse | 24 | 175.3 | 173.2 | +2.1 |
| v24_order, layer 6 | v41f, again | 24 | 250.3 | 248.1 | +2.2 |
| m96, layer 0 | m4, moe | 96 | 2002.9 | 1947.1 | +55.7 |
| m24, layer 1 | m4, moe | 24 | 547.8 | 486.8 | +61.0 |

A layer with 24 experts was scaled up to 96 with the part of its time that does not grow with their number, 11.0 us for V4.1-Flash (from the kind that was measured with both). The step
then has these layers in place of the calculated ones; nothing else of the step changes, and layers without a measured one of their kind keep their calculated time. With the better split of the activation RAMs
(`m96_spaces` in all 63 expert layers) the step of M4 takes 135.6 ms.

## Speed and size of the runs

| Run | Cycles in the window | Layers of the model (time of the flash at 192 GB/s) | Sums compared bit for bit | Cycles per second | per second of a processor |
|---|---|---|---|---|---|
| v96 | 666,951 | 1.14 of 96 experts each | 400,640 | 1,369 | 2,850 |
| v24 | 175,200 | 1.19 of 24 experts each | 80,960 | - | - |
| v24_order | 1,246,390 | 8.49 of 24 experts each | 35,840 | 848 | 3,266 |
| v24_shift1 | 367,828 | 2.50 of 24 experts each | 15,360 | 1,051 | 3,791 |
| v24_3us | 409,303 | 2.79 of 24 experts each | 159,264 | - | - |
| v24_default | 201,153 | 1.37 of 24 experts each | 5,120 | 1,493 | 2,939 |
| v22_pins | 188,936 | 1.40 of 22 experts each | 10,240 | 1,743 | 3,276 |
| m96 | 2,002,857 | 1.03 of 96 experts each | 304,640 | 1,030 | 2,621 |
| m96_spaces | 1,903,537 | 0.98 of 96 experts each | 304,640 | 1,306 | 2,547 |
| m24 | 547,782 | 1.13 of 24 experts each | 217,728 | 1,345 | 2,528 |
| m24_live2 | 515,971 | 1.07 of 24 experts each | 7,168 | 1,871 | 2,968 |
| m11_pins | 268,067 | 1.21 of 11 experts each | 14,336 | 1,161 | 2,834 |

A step of V4.1-Flash has 40 layers and takes about 31 ms, 31 million cycles; one of M4 has 64 and takes 138 ms. At this speed one channel for one step would run three hours and thirteen hours. So the runs stop
after the layers in the table.


## How to repeat it

```
python tb/perf/run.py lint
JOBS=2 python tb/perf/run.py build                       # 35 to 60 minutes and 3 GB on a busy machine; the simulator is 7 MB
python tb/perf/run.py run AS=v24 MODEL=v41f EXPERTS=24 LAYERS=3 SAMPLE=16 US=376.1 BLOCKS=7131 K_SHARE=224 RING=0.464 / AS=v24_shift1 OF=v24 SHIFT=1 \
    / AS=v24_order OF=v24 LAYERS=7 US=376.1,320.9,552.7,376.1,738.3,376.1,676.0 BLOCKS=7131,4431,9178,7131,11181,7131,10545 / AS=v24_3us OF=v24 TR=3000 US=424
python tb/perf/run.py run AS=v96 MODEL=v41f EXPERTS=96 LAYERS=3 SAMPLE=16 US=376.1 BLOCKS=7131 K_SHARE=224 RING=0.464
python tb/perf/run.py run AS=m24 MODEL=m4 EXPERTS=24 LAYERS=3 AFTER=2 SAMPLE=all US=941.4 BLOCKS=8194 K_SHARE=32 RING=0.488
python tb/perf/run.py run AS=m96 MODEL=m4 EXPERTS=96 LAYERS=2 AFTER=1 SKIP=0 SAMPLE=16 US=941.4 BLOCKS=8194 K_SHARE=32 RING=0.488 / AS=m96_spaces OF=m96 AT=pause SPACES=1,3,2,2
python tb/perf/run.py run AS=v22_pins MODEL=v41f EXPERTS=22 RES=8 LAYERS=3 AFTER=2 SAMPLE=16 US=343 BLOCKS=7131 RING=0.5 K_SHARE=128
python tb/perf/run.py run AS=m11_pins MODEL=m4 EXPERTS=11 RES=1 LAYERS=3 AFTER=2 SAMPLE=16 US=800 BLOCKS=8194 RING=0.5 K_SHARE=64
python tb/perf/run.py run AS=m24_live2 MODEL=m4 EXPERTS=24 LAYERS=2 AFTER=1 SKIP=0 SAMPLE=16 US=941.4 BLOCKS=8194 K_SHARE=32 RING=0.488 SPACES=2,3,2,2 LEAD=2
python tb/perf/run.py run AS=v24_default MODEL=v41f EXPERTS=24 LAYERS=2 AFTER=1 SKIP=0 SAMPLE=16 US=376.1 BLOCKS=7131 K_SHARE=224 RING=0.464 SPACES=1,3,1,1 LEAD=1
python tb/perf/compare.py md                             # measured beside calculated: the tables of this page, results/perf_compare.json
python tb/perf/ring_calc.py                              # the best ring for M4, calculated with the measured rates
tb/perf/tile/run_tile.sh build/tile 8 1                   # the fast tile against the circuit, 8 rows, seed 1
```
Each command starts both dies once (4 minutes of a processor); runs with `OF=` are copies of the run they name just before the end of its first layer.

## Not in it

- **One channel of 64.** The 16 channels of a stack wait for each other at every lot, because each of them holds a sixteenth of every expert. Here the other 15 do everything at the same time as this one. A page that
  is read twice delays only its own channel, so a stack meets such delays up to 16 times as often as this channel does: the loss by second reads above is a lower limit.
- **No attention circuits, no mesh, no control processor, no firmware.** Attention is its pause and its reads from HBM.
- **No rewrites beside the reading.** The DMA of the compute die is not in this bench (its port of the link end and the strip files of its designer have to go in, then a new build).
- **128 planes.** 114 planes do not fit the circuits yet: the address map takes powers of two only.
- One clock for both dies (`CLOCKS=2` exists in the bench, no run was made). No bit errors in the flash (`RBER=0`), no errors on the wires of the link.
- `TILE=rtl` and `DEC=rtl`: no whole layer has been run with the circuits of the tile's rows and of the decoder in place of the two programs; the tile was compared at 8 rows, not at 32.
- The simulator has not been compiled again from the final files (only translated and compared, see above); the command lines of this page were used for the first start only, not to repeat every run.
