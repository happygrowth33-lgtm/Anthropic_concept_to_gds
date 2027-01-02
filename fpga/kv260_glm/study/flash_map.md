> Study document of 2 January 2027, written by one engineer of the cloud session and kept as written.
> Later findings overturned parts of it: see [PLAN.md](../PLAN.md), section 5. `S` and `<work>` stand for work folders of that session; those files are not in the repository.

# flash_map: an SSD as the flash cells under our base die, and how a model gets onto it
2 January 2027. Repository `push_new` = main 7511df9; paths below are relative to it. M = measured/run here, R = read in a file, C = calculated, W = web, P = proposal.

## 0. Answer
It works at the border we already have: the core-die pins of `hbf_channel` (`nc_* nr_* np_* nd_* nq_* ni_*`). Replace `tb/hbf_boot/nand_full.sv` by a small circuit with page latches in FPGA RAM; a Linux program fills them from the SSD. The read path puts no upper limit on tR (R), and runs here with tR = 60,000 cycles were clean (M). Base-die RTL can stay as it is, at reduced parameters.

What is harder than it looks:
1. **Address space.** The experts take 150.6 to 159.5 GiB; a channel addresses 32 GiB at most, and with the 16 or 32 planes that fit an FPGA only 4 or 8 GiB. A window register in the bridge is needed: one layer per window.
2. **The engine reads every expert of every layer** before it knows the choices: 161.7 to 171.2 GB per step without check bits, 482 s per step at an assumed 400 MB/s with them. Reading only the chosen experts would be 13.4 s for one token, and needs a change of `eng_announce`.
3. **Published NVFP4 is not "a scale per 32".** It has a scale per 16 (W): our format `fp4_16`. Each tensor also has an FP32 global scale, for which our engine has no place.
4. **The base die erases and programs at every start.** A strictly read-only SSD model would end in `fatal`. Writes need a volatile overlay.
5. **288 experts on one stack do not fit the engine** (`E_W` = 7: 128), nor do fewer than 8 channels (`GD_W` = 4: 16 down groups).
6. **No program reads a real checkpoint today.** All weights in the benches are random numbers.

## 1. The interface to the cells (R)
Contract: `docs/design/hbf_read.md` ("Core-die side"), `tb/hbf_boot/nand_full.sv` lines 1-36, ports of `rtl/hbf/hbf_channel.sv`. One clock; two core-die channels c = 0, 1; plane p is on channel p[0].

| Signals | Width per c | Meaning |
|---|---|---|
| `nc_valid/ready/op/plane/row/lvl` | op 3, plane PL_LG, row 7+BLK_LG, lvl 3 | 0 SENSE, 1 PROG, 2 ERASE, 3 DROP, 4 RESET. row = {physical block, page of the block}; lvl = read voltage stage. A command waits unchanged for ready |
| `nr_ready` | 1 | low after power-up and after RESET; only RESET is allowed then |
| `np_data[p]` | per plane | I/O latch holds a sensed page; low for at least one cycle between two pages |
| `np_idle[p]` | per plane | array idle, sense latch empty; low for at least one cycle after a SENSE was taken |
| `np_fail[p]` | per plane | last program or erase failed; comes together with idle |
| `nd_valid/plane/beat/free` | beat 5 | asks for 1,152 cells (128 + 16 bytes); `free` empties the latch |
| `nq_valid/data` | 1,152 | answer after a FIXED number of cycles (TDL, 8 in the model). **No back-pressure** |
| `ni_valid/plane/beat/data` | 1,152 | fills the latch before a PROG; the last beat may come with the PROG |

**Sizes.** Page 4,096 bytes of data = 64 words of 512 bits. Each word is stored as 576 cells, so a page is 4,608 bytes raw (512 spare). 1,024 pages per block; 64 host blocks + 4 spare + 1 table block per plane; 128 planes; 32 GiB per channel. Parameters: PL_LG 4..8, BLK_LG 3..10.
**Code.** BCH over GF(2^10), t = 6, per **64 bytes of data**: [511:0] data, [571:512] check bits, [572] parity, [575:573] markers = 0 when programmed (`rtl/hbf_ecc/bch_code_pkg.sv` 1-15). Seven errors are always detected.
**Scrambler.** Data are XORed before the encoder with a pattern of {page of the block, plane, beat}, not of the block (`rtl/hbf/hbf_scr.sv`). The image must hold scrambled data.
**Times of the product.** tR 2 us, program 75 us, erase 3 ms (`docs/hbf_base_die.md`).

**Limits that the logic puts on waiting**

| Where | Limit | Meaning for an SSD |
|---|---|---|
| read path `hbf_rd_*` | none found | a sense may take any time |
| `hbf_boot` `LIMIT` | 16,000,000 cycles per operation (160 ms at 100 MHz) | keep table pages in DDR |
| `hbf_rd_lane_ctl` | a limit only for pages answered "later" | plain waiting is fine |
| controller `PLACE_LIMIT` (`sw/ctl/play.c:7`) | 250,000,000 cycles for a place in a queue or the end of a step | must be raised, or every step fails |

**What the base die does on its own.** Directory with two 4 KiB buffers per plane; look-up of logical to physical block; repeated reads at other levels (by itself after reset, or by the host with RETRY_HOST); page status; wear, spare and bad blocks; read counters that ask for a rewrite after 500,000 reads of a block; collection, scrambling, encoding and programming of written pages; heat control; start-up.

**Start-up tables** (`hbf_boot_pkg.sv`, `tb/hbf_boot/ref_boot.py`). One copy lies in physical block 68, on a pair of planes among planes 0..7: page 0 has a mark, then entries of 40 bits, 12 per word (map of all host blocks, then state of all physical blocks); page D has 64 marks with a CRC-32. Full size: 17,024 entries, D = 23 pages (C). These words use their **own** pattern (`pattern()`), not `hbf_scr`, and the same BCH code. Contents count as valid only if the newest copy says `stopped`.
After loading such a copy the state machine goes S_FIXED -> V_PICK -> V_ERASE -> V_PAGE -> S_CLEAR: it writes a new copy on another pair and erases the old one **before** `run`. If nothing can be written: V_NONE, `fatal`.

**Runs here (M)**, on a private copy, real `hbf_rd_core`, 16 planes, Verilator, seed 1:
- The model changed so that `np_idle` stays low until the I/O latch is free, that is **one latch per plane**: `read PL_LG=4` passed 30 of 30.
- The same with tR = 60,000 cycles (`latency`): right in the three cases that had finished (4 KiB and 64 bytes with host retries, 4 KiB with base-die retries): first beat 86 cycles after tR. I ended the run before the fourth.
- Not covered: the whole `hbf_channel`, `hbf_boot` and the write path with one latch. Logs: `dbg/fpga/flash_map/read.log`, `lat.log`.

## 2. How experts lie in flash, and how they are asked for (R)
**What the names are.** `LAYOUTS=` and `m4_128_sorted` are access patterns of the bandwidth bench (`tb/test_bandwidth.py`): which M4 experts 128 requests touch, read in address order. They build no flash contents. "Superblock" (`sw/ctl/care.c:3`) = the same block of all 128 planes, the unit of rewriting. `tools/soc/mkpkg.py` only writes die sizes into an SV package. MFlashKV gave us three principles (settle early what is read, read whole pages, separate asking from receiving; `docs/npu_hbf_design.md` section 5), not an index from tokens to pages.

**The rules:** `tools/soc/soc_ref.py` `put_flash`, `mktable.py` `experts()`, `tb/m4.py` `pack_groups`.
1. An expert lies on ONE stack, in equal parts on all its channels. Group g on channel c holds outputs 32(g NCH + c) .. +31.
2. Order on a channel: layer, expert, first gate+up (rows interleaved by `join_gate_up` in `tb/vec/ref.py`), then down.
3. Four lanes: lane p owns every fourth page. Channel page = 4 x lane page + lane. Each lane has 8 of the 32 outputs of a group.
4. Within a lane: group, then units. A unit is one beat of 64 scales (8 outputs x 8 scales), then 8 beats of codes (scale per 16) or 16 (scale per 32). Two codes per byte, low nibble first. Each part is padded to whole pages.
5. Plane = page modulo planes: consecutive pages lie on all planes in turn.

There is **no table of experts**. First lane page = layer x experts x (pages of both parts) + e x pitch. `eng_layer` carries the layer's first page; `eng_const` carries the sizes.

**How the compute die asks.** `eng_announce` announces G0 G1 D0 G2 D1 ... for ALL experts of a layer, before any choice is known. `hbf_rd_lane` turns this into 64-beat bursts of one aligned page: `addr = {lane page, lane, 12'b0}`, ARUSER[2] batch hint, [8:6] read level. Lane page 22 bits, AXI address 36 bits; bit 35 is refused by the base die.

**GLM-5.3-Flash (C; input 4,096, width 2,048).** The shape is the same as `v4flash` in `tb/m4.py`, so the bench already knows it.

| | scale per 16 (`fp4_16`) | scale per 32 (`fp4_32`) |
|---|---|---|
| pages per expert | 3,456 (14.16 MB) | 3,264 (13.37 MB) |
| padding | 0 | 0 |
| a layer, 288 experts | 995,328 pages, 3.797 GiB | 940,032 pages, 3.586 GiB |
| 42 layers, data | **171.2 GB** (159.5 GiB) | **161.7 GB** (150.6 GiB) |
| 42 layers, 4,608-byte pages | **192.6 GB** | **181.9 GB** |
| lane pages G+U / D with 16 channels | 36 / 18 | 34 / 17 |

Padding is 0 for 1, 2, 4, 8 and 16 channels.
The draft (MTP) layer is not in these numbers. If it has the same experts it adds 1/42; not confirmed.

**Engine limits.** `E_W`, `GD_W` and the width of `cfg_grps` (6 bits) are constants in `rtl/engine/eng_pkg.sv` and port lists. As built, GLM needs at least 8 channels and at most 128 experts per stack. One physical channel with one stack needs E_W = 9, GD_W = 7, wider `cfg_grps` and row names. Alternative without that change: present several logical stacks and channels one after the other. This choice belongs to the design of the compute side.

## 3. The bridge (P)
Name here: `nand_ssd`. It has the ports of `nand_full` without `cfg_*`/`bk_*`, plus AXI-Lite (registers) and an AXI master to the board's DDR. Placed where `nand_full` stands, below `hbf_pins`.

    hbf_channel -- pins --> [nand_ssd: state per plane, latches] --AXI--> DDR: request ring, page cache --> Linux program --> SSD

**Closest template:** `tb/hbf_boot/nand_full.sv`: it has everything start-up needs (RESET, `nr_ready`, erase, interrupted writes). `tb/hbf/nand_model.sv` is shorter but has no RESET. `tb/hbf_ch_model.sv` stands at the AXI side and would bypass our base die: wrong place.

**What it answers, and when**

| Event | Answer |
|---|---|
| SENSE | `np_idle` low next cycle. Request {tag, window, row, plane, lvl} to the ring. When all 4,608 bytes are in the latch AND cfg_tr cycles are over: `np_data` high |
| `nd_*` | 1,152 cells from RAM exactly TDL cycles later. Only from a full latch, so the SSD can never cause a gap |
| `nd_free`, DROP | `np_data` low for at least one cycle, then `np_idle` high (one latch per plane) |
| RESET | `nr_ready` low. Pages still under way get an old generation number and are thrown away when they arrive. Then `nr_ready` high |
| PROG, ERASE | see below |
| SSD error or removal | never invent data. After N tries deliver a page with 7 or more wrong cells per word, so that OUR decoder reports it as lost, and set a sticky error |

**tR and busy.** tR shown = max(cfg_tr, real arrival). `np_idle` carries both. Count the two causes apart; otherwise nobody can tell flash waiting from USB waiting. With all pages already in DDR, cfg_tr can play 2 us (200 cycles at 100 MHz).

**Address to file offset**

    page  = window * W + ((phys << BLK_LG | page_of_block) << PL_LG | plane)      phys < 64
    offset = base + 4608 * page          W = 2^(6 + 10 + PL_LG) pages

- Window = layer. 16 planes give 1,048,576 pages (4 GiB); a layer needs 995,328, so **one layer per window fits**. 32 planes give 8 GiB: two layers, or one.
- The map in the saved tables is the identity. So the file is sequential in exactly the order of the addresses.
- Blocks 64..68 (spare, tables) never go to the file but to the overlay.
- 4,608 bytes do not match 4 KiB sectors: 8 pages = 36,864 bytes = 9 sectors. Read in multiples of that, in practice 4 to 16 MiB.

**Window rules** (otherwise wrong weights without an error):
1. The reader runs ahead into the next layer. So no `eng_layer` may go out before the sums of the layer before are out and the lanes are empty.
2. Then flush the two buffers per plane: a page of the old window has the same address as one of the new. Either read two dummy pages per plane from rows not used next, or reset the channel. Then switch.
3. The request carries the window number, and a canary page per window (magic, layer, image hash) is read by the controller first.
4. **No rewriting (care off).** A rewritten block would move for all windows at once. Set RDLIM to its largest value (1,048,575). With a window per layer a block is read about 42 x 1,024 times per step, so the reset value of 500,000 would be passed after 12 steps.

**Programs and erases.** Not refused: a failed program marks a block bad and uses up spares. Not written through either: then the copy "stopped" would be gone after the first start.
- Default: **volatile overlay** in DDR for blocks 64..68. 8 planes x 24 pages x 4,608 bytes at full size are below 1 MB (C). PROG waits for the DMA and cfg_tprog, ERASE for cfg_ters; both end well. Each new start of the bridge sees the clean image again. Honest consequence: power-loss recovery is not tested.
- A program or erase of blocks 0..63 in a model window: complete it into the overlay and set a sticky error. It should never happen.
- Separate test mode: a scratch window with full write-back to a scratch file, for the write path and restart.

**Parity: store it.** The 4,608-byte page comes from the SSD as it would lie in the cells. Then our descrambler and decoder do real work on every word, and errors can be planted. Cost: 12.5 % more file and transfer. Alternative: store 4,096 bytes and add `hbf_scr` + `bch_enc` in the bridge; saves transfer, costs logic, and the decoder then checks only the way inside the FPGA.

**Planting errors on purpose.** In the server or, better for speed, as an XOR on the way into the latch, from a list {page, word, mask, level} or a seeded rate:
- 1 to 6 wrong cells: corrected, counters must match the list. 7: must be reported as lost, never miscorrected.
- "Readable at level n only": 7 wrong cells unless `nc_lvl` = n. Tests the repeated reads.
- Independent check: the server keeps a CRC per 4 KiB page of plain data; the host compares after the decoder.

**RAM (C).** 1,152 bits in one cycle need 16 block RAMs of 72 x 512 per core-die channel. The K26 offers 144 block RAMs, 64 UltraRAMs, 117,120 LUTs, 1,248 DSPs (R: Vivado reports of the other agent, a run record of the other agent and neighbours).

| Planes | Latches, 1 per plane | 2 per plane | Page buffers of `hbf_rd_core` (8 x planes*16 x 514) |
|---|---|---|---|
| 16 | 32 block RAMs (half full) | 32 block RAMs (full) | 64 block RAMs |
| 32 | 32 block RAMs (full) | 64, or 32 UltraRAMs | 64 block RAMs |
| 128 | 32 UltraRAMs | 32 UltraRAMs (full) | 64 UltraRAMs: does not fit beside them |

Recommendation: 16 planes, two latches, 32 block RAMs; or 32 planes with one latch. Base die plus bridge then take about 96 of 144 block RAMs, before the block tables and the write path. Narrower memories read twice per beat are possible only with a changed contract, because `nd_*` can ask in every cycle.

**Server on Linux.** Reserve DDR: request ring, overlay, and a page cache of at least 64 MB, which covers several experts, so G0 G1 D0 ... stays sequential on the SSD. Few large asynchronous reads (O_DIRECT), ahead of the requests, because the order is fixed. The base die itself asks for only 2 pages per plane (32 or 64 pages): without reading ahead in software every 4 KiB becomes a USB command.

**Speed (C).** X31: up to 1,050 MB/s, USB 3.2 Gen 2 (W, Tom's Hardware, skhynix.com). The rate on this board is NOT measured; 400 MB/s below is an assumption for a 5 Gb/s port.

| Read per step, 4,608-byte pages, scale per 16 | 400 MB/s | 1,050 MB/s |
|---|---|---|
| all 288 experts x 42 layers (the engine as built) | 482 s | 183 s |
| 8 chosen experts x 42, one token | 13.4 s | 5.1 s |

More tokens in one step share the first number, so a batch makes the built design look better. For one token `eng_announce` needs a mode "choices first, then only those parts"; the page calculation stays the same.

**Order of proof:** (1) `nand_ssd` in Verilator with a C model of DDR and server, against the tests of `nand_full` and a whole-channel start from a saved table. (2) On the board: start, `run` = 1, `st_start` = 3 (tables loaded, data kept). (3) One layer read back, CRC per page. (4) Planted errors. (5) The engine on one expert against numpy. (6) The window switch.

## 4. The image builder
**Input.**
- FP8 release `zai-org/GLM-5.3-Flash`, 329 GB (`glm-5.3-flash.toml`).
- FP4 build `RedHatAI/GLM-5.3-Flash-NVFP4`: "MoE experts quantized to 4-bit" (W: vLLM recipe on GitHub). Other NVFP4 builds are about 181 GiB (W, search results). Red Hat's own size not confirmed.
- NVFP4 in compressed-tensors: `weight_packed` (two codes per byte), `weight_scale` (E4M3 by default), `weight_global_scale`; group size **16** (W: source on GitHub). That these names stand in the Red Hat files is likely, not confirmed: huggingface.co is not reachable.

**Correction for our files:** `glm-5.3-flash.toml` has `weight_run = "fp4_32"` beside an NVFP4 build. The NVFP4 build is `fp4_16`, which the engine also has (`cfg_s32` = 0). Use `fp4_16` if that build is the source.

**Steps per group of weights**

| Weights | Target | Place |
|---|---|---|
| Experts: gate, up, down, 42 layers, 304.4 billion | E2M1 codes, E4M3 scale per 16 | flash image, section 2 |
| Everything else, about 15.6 billion (attention, 3 dense layers, shared experts, router, index, embedding, head, vision) | FP8 (E4M3), gains BF16, router bias 24 bits | our design keeps them in HBM: about 15.6 GB at a byte each. The board has 4 GB (from the SOM's general description, not confirmed in a data sheet). A second region on the SSD has to be loaded layer by layer |

1. Read shard by shard; map tensor names; check shapes. In transformers experts are one tensor per layer, `gate_up_proj` [288, 4096, 4096] and `down_proj` [288, 4096, 2048] (W: modeling_glm5_next.py); the names in the files may differ.
2. Bring codes and scales into our form. **The global scale:** the engine multiplies with integer E4M3 scales and has one exponent per part for the whole stack (`cfg_exp_i/o/d`), not per expert. So the FP32 factor of each tensor has to go into its scales: new scale = round to E4M3 (scale / global x 2^k), k common to all experts. This rounds again (up to about 6 % per scale) and can leave the range. Cleaner: quantise the FP8 release ourselves with scales per 16 and a common power of two. Measure the error per tensor either way. I did not confirm the exact formula (scale divided by global).
3. Pack: `join_gate_up`, `pack_groups`, `to_pages`, lanes, channels.
4. Scramble with `hbf_scr` for the final {page, plane}, add check bits: 4,608 bytes per page.
5. Write in address order, layer windows aligned; canary page; CRC per page.
6. Saved tables: identity map, all blocks full (`next` = 1,024), `stopped` = 1. Exactly as `tb/two_die/run.py` `full_flash` and `tb/soc/connected/images.py` `table` do it.
7. Manifest: image version, source hashes, sizes, format, k per part, offsets, hash per layer.
8. Step tables from `mktable.py` with the same numbers.

**Tried here (M):** `dbg/fpga/flash_map/pack_try.py` packs one random expert of GLM's shape for 16 channels: 3,456 and 3,264 pages, no padding. 600 words agree with `encode()` of `tb/hbf/ref.py`, the scrambler with `tb/hbf_wr/ref_wr.py` for 200 pages. On one core of the loaded machine packing ran at 161 to 219 MB/s, scrambling + check bits at 44 to 46 MB/s in numpy. So 171 GB take about 1.4 h on one core (C), a C version much less.

| Piece | State |
|---|---|
| Packing | exists: `tb/m4.py`, `tb/vec/ref.py`, `tools/soc/soc_ref.py` put_flash |
| Check bits, scrambler | exist as references: `tb/hbf/ref.py`, `tb/hbf_wr/ref_wr.py`; fast version: my trial |
| Saved tables | exist: `tb/hbf_boot/ref_boot.py` (`Sizes`, `entries_of`, `cells_of`) |
| Loading through our own write path | exists in simulation: `tb/soc/die/flash_image.py` (random weights), `sw/ctl/load.c` (HBM to flash) |
| Step tables | `tools/soc/mktable.py`, tried on `demo_a`/`demo_b`; attention of kind `delta` and hyper-connections not checked by me |
| safetensors reader, name map, conversion with global scale or own quantiser | **missing** |
| Streaming writer, manifest, verifier | **missing** |
| Windows, bridge, server, loading of the fixed weights | **missing** |

**Also open on the compute side:** the model clamps gate (max 10) and up (+-10) (W: modeling_glm5_next.py); I found no clamp in `rtl/` (search for climg/climu: nothing), and `soc.md` section 19 says the same of this model. Activations are FP8 in the release, 4 bits in our engine. So the result will differ from the FP8 release; compare with a software reference of exactly our arithmetic.

**Size on the drive (C):** experts 192.6 GB (scale per 16, with check bits) + about 15.6 GB fixed = **about 208 GB**; 197.5 GB with a scale per 32. A 512 GB X31 holds the image, but not together with the 329 GB release and the work of converting. Convert on another machine, or shard by shard.

## 5. What an SSD cannot show
| Real flash | Why not here |
|---|---|
| raw error rate, its spread, growth with age, heat and reads | the drive corrects with its own code and hides it; our decoder sees only errors that we plant |
| read voltages: whether another level helps | `nc_lvl` reaches no cell; planted rule only |
| tR, program and erase time, planes at work together | the time is USB + controller + cache + DDR; cfg_tr only plays a number |
| wear, retention (24 h at 85 C), read disturb, factory bad blocks | the drive moves and refreshes data by itself |
| half-finished programs after a loss of power | the overlay is gone; the drive has its own rules |
| 3.07 TB/s, 2,810 vertical wires per channel, heat of the stack, UCIe PHY | not present |

**Allowed claim:** "Our base-die logic, at reduced size, served real GLM weights from a file in our cell format, with our code, our tables and planted errors, and delivered them right." **Not allowed:** anything about HBF cells, the error rate of flash, speed, energy or lifetime. That SK hynix makes the drive proves nothing about HBF.

## 6. Not checked
- "X31" = Beetle X31: assumption of the task. Its real speed on the KV260's USB port.
- Fit, clock and logic use of the base die on the K26 (others work on that).
- Tensor names, file sizes, quantisation settings of the real checkpoint.
- One latch with the whole channel, start-up and write path; the window switch and its flush: by reading only.
- `mktable.py` was not run for GLM-5.3-Flash.
- Which of the later files on `origin/work/cpu-mesh-dma` change this; I read only its WIP.md and the list of changed files.

## Sources from the web
- X31: https://www.tomshardware.com/news/sk-hynix-beetle-x31-ssd , https://ssd.skhynix.com/beetle_x31 , 2 TB: https://www.tomshardware.com/pc-components/external-ssds/sk-hynix-beetle-x31-2tb-review (search results, pages not opened)
- https://raw.githubusercontent.com/vllm-project/recipes/main/models/zai-org/GLM-5.3-Flash.yaml
- https://raw.githubusercontent.com/vllm-project/compressed-tensors/main/src/compressed_tensors/compressors/nvfp4/base.py
- https://raw.githubusercontent.com/huggingface/transformers/main/src/transformers/models/glm5_next/modeling_glm5_next.py (and configuration_glm5_next.py)
- NVFP4 builds of about 181 GiB: search results for huggingface.co, pages not reachable
