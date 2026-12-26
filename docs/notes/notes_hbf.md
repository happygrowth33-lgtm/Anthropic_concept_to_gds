> **Notes of the designer of this block**, written for the other designers while the work went on. `$S` = their scratch folder, which is not in this repository.

# Block `hbf` part 1: read path of the HBF base die, one host channel

Files: `rtl/hbf/` (top `hbf_rd_core.sv`), `tb/hbf/` (benches, NAND model, reference, runner, planted bugs), `results/hbf_read_*.json`.
Spec = OCP HBF v0.7.0, "l." = line of `$S/spec/spec.txt`. Brief = `docs/design/hbf_read.md`. S = $S.
Commands from the repository root with `export PATH=$S/eda/bin:$PATH BUILD_ROOT=$S/build/hbf JOBS=1`.

## Requirements and sources
| Requirement | Source | State, test in `tb/hbf/test_hbf_read.py` |
|---|---|---|
| Two core-die channels per host channel | 4.6, l. 904 | built |
| ECC decoding, read counter per block | 4.4, l. 695, 702 | decoder of `rtl/hbf_ecc`; the counters are part 2, hook here |
| ARUSER, RUSER, ARID | table 8, l. 1369-1455 | met: `codes`; ARUSER[1:0] /= 0 is answered 0x3 here |
| Four read ports, ID 14, address 36, length 8, user 9, data 512, resp 3 bits | tables 10, 11, l. 2075-2190 | met |
| 64-byte reads; bursts of 1-64 beats inside a page, else 0x3 | 5.3.1 rule 1, l. 2199; brief | met: `pages`, `mixed`, `codes` |
| Order inside an ID, none between IDs | 5.3.1 rule 5, l. 2214 | met: `same_id`, `id_comes_back`, `id_table` |
| Senses of a plane in the order of the requests | 5.3.1 rule 6, l. 2219 | met; between ports it is the order in which the questions reach the directory (AXI has none) |
| Two buffers per plane, third page evicts the older after its last beat | 5.3.1 rule 7, l. 2221; NCBB l. 2948 | met: `cache_rules`, checked in every test with one port per plane |
| Hits served at once, also while the plane senses | 5.3.1 rule 8, l. 2224 | met: `independent`, `cache_rules` |
| Retry by the host or by the base die | 5.3.1 rule 9, l. 2226 | met: `retry_by_host`, `retry_by_base_die`, `stages_ahead` |
| Regular reads gather, batch reads do not wait | 5.3.2, l. 2229-2250 | met: `batch`; timer 0 by default |
| Pending write 0xA | 5.4.3, l. 2304 | hook, for the whole page: `codes`, `writer` |
| Codes 0x0 0x1 0x3-0xA with information; a block given up answers 0x1 from then on | table 12, l. 2316-2423 | met: `codes`; 0x2 is not used |
| Light throttling slows down; severe: 0x9 for new commands, ARREADY low once the old ones are done | 9.2, l. 4636-4725 | met: `throttle_light`, `throttle_severe`, short spells in `anything` |

The specification contradicts itself in three places; we follow the brief: table 8 gives ARUSER[2] to "read type" and lists [5:2] as
reserved; 5.3.2.2 puts the batch hint on user bit 0; table 12 calls the data of an erased page invalid (we send zeros and SLVERR).

## Architecture
```
 4 x AXI read port                                                                    2 x core-die channel
 hbf_rd_port 0..3 -- question {page} --> hbf_rd_dir 0..3 --> hbf_rd_sense -----------> nc_* SENSE
   |  lists of waiting      (hbf_rd_xbar)  one hbf_rd_plane     look-up, throttling,
   |  commands (RAM)                       per plane            batch timer
   |                                          |  ^
   +<---- beats ---- page buffers 0..3 <--- hbf_rd_fill 0..1 <--- 2 decoders each <--- nq_* 128 B per ns
                     (RAM, 64 B per ns and port)
```
- Planes fall into four groups by plane[1:0]. Group g has its own directory and page buffers and sits on core-die channel g[0].
  With 4 KiB interleave port p only meets group p; any other pattern shares the groups through the 4 x 4 switch.
- A **port** checks the command and the use of its ID (two bits per ID in RAM), asks the directory which buffer the page has or gets, and
  puts the command into a list of that buffer (lists of 64 commands, 2^LST_LG = 64 per port at 128 planes). Pages that are ready are
  served in the order in which they got ready, one beat per cycle.
- A **plane** holds two buffers with the states look-up, wait, sense, transfer, full. A question takes two cycles, its answer
  reaches the port three cycles after the grant. A refused question (both places in use) is repeated every 11 cycles; from the
  first refusal on the older page takes no new commands, so nobody starves. Four ports get the places of a plane in turn.
- **Nothing sees all planes in one cycle**: a plane sees itself, a directory a quarter of them through round-robin trees with registers.
- With `cfg_retry_host` = 1 beats leave while the rest of the page is still on its way (cut-through); with 0 a page leaves when all of it
  is right, after up to `cfg_max_lvl` repeated senses.

## Interface (`hbf_rd_core`, parameters PL_LG 4..8, BLK_LG, LST_LG)
- Host: `ar_*`, `r_*` as `[3:0][..]`, names of `rtl/m4_slice.sv` plus `r_resp`, `r_last`. ARREADY is low for 512 cycles after reset
  (ID tables are cleared). RRESP = SLVERR and data 0 for every code but 0x0 and 0x5.
- Core dies: `nc_ np_ nd_ nq_` of the brief. Besides: `np_idle` low for at least a cycle after a SENSE, `np_data` low for at least a cycle
  between two pages. `tb/hbf/nand_model.sv` checks every step and stops at misuse.
- Read counter: `ev_sense, ev_block`; look-up `lk_valid, lk_block` with `pw_page` -> next cycle `lk_retired, lk_over, pw_hit`.
  Lost page at the last stage: `ue_valid, ue_block` -> next cycle `ue_retire` (then 0x8, and 0x1 from now on). `pe_*`: log of every page.
- Writer: raise `wr_busy[plane]`, wait 4 cycles, then until `rd_lat[plane]` is low; the plane is yours until `wr_busy` falls.
  `rd_pend` tells of older reads that still want the plane. `inv_valid, inv_page` after the last moment at which old data could be
  sensed; reads under way keep the old data.
- Memories at 128 planes, all 1 read + 1 write port, no guarantee needed for reading a word while it is written: page buffers
  **8 x 2,048 x 514** (1 MiB of data), command lists 4 x 4,096 x 27, IDs in use 8 x 512 x 32 with bit enables.

## Numbers measured (final files; decoder `rtl/hbf_ecc/bch_dec.sv` unless DEC=sw)
Bandwidth in GB/s with the four `rtl/hbf_rd_lane.sv` as host and a link of 192 B per ns; "model" is `tb/hbf_ch_model.sv` in the same bench
(`MODEL=1`). `TR=<ns> LAYOUTS=<layout> python tb/hbf/run.py chan BANK_LG=5` (16 planes: `TR=5000 SENSE=250,350 .. BANK_LG=2`; single
reads: `TR=1000,2000 python tb/hbf/run.py single BANK_LG=5`) -> `results/hbf_read_bandwidth.json`

| Planes, tR | `stripe` | `m4_128_sorted` | `m4_1_random` | `m4_1_sorted` |
|---|---|---|---|---|
| 128, 2 us | 192.0 (model 192.0) | 192.0 (model 192.0) | 191.3 (model 191.4) | |
| 128, 3 us (at most 174.8) | 174.6 (model 174.8) | 174.5 (model 174.8) | | |
| 16, 250/350/5,000 ns | | 192.0 (model 191.9) | 162.9 (model 162.7) | 179.2 (model 179.1) |
| 128, 64 single reads per page | 192.0 (model 192.0) at 1 us; 192.0 (model 192.0) at 2 us | | | |

Asked for: 191 at 2 us, 99 % of 174.8 at 3 us. In the single-read rows 16,384 reads are outstanding. The design loses 0.1 % where the planes are
the limit: their senses start tR + 4 cycles apart (all 2,048 gaps at 3 us; status register, arbiter, command register), in the model tR. The rate with 16 planes depends on
the window because a plane opens a block only every 634 us: `results/bandwidth_BANK_LG2_blk.json` has 164.9 for `m4_1_random`, which the
model reaches over 1.27 ms; all windows here are 0.46 ms or less.

Unloaded: `python tb/hbf/run.py latency PL_LG=7` -> `results/hbf_read_latency.json` (from AR accepted, 24 pages each; asked for: below 150)

| ns beyond tR, first / last beat | from the array | already in a buffer |
|---|---|---|
| 4 KiB burst, host retries | 46 / 109 | 18 / 81 |
| 4 KiB burst, base die retries | 77 / 140 | 18 / 81 |
| 64 byte read, host retries | 46-72 / 46-72 | 18 / 18 |
| 64 byte read, base die retries | 77 / 77 | 18 / 18 |

Synthesis: `python tb/hbf/synth.py` -> `results/hbf_read_synth.json` (ASAP7 typical, 1,000 ps with 200 ps taken at each port, no wires, 128 planes)

| Unit | per channel | area um^2 | minimum period ps | worst path |
|---|---|---|---|---|
| hbf_rd_port | 4 | 5,353 | 694 | r_ready -> of[1][479]$_DFFE_PP_ |
| hbf_rd_dir | 4 | 3,528 | 746 | u_xq.rp[1]$_DFFE_PN0P_ -> xf_lvl[0] |
| hbf_rd_xbar | 1 | 2,364 | 631 | bq_b[15] -> pb_raddr[27] |
| hbf_rd_sense | 1 | 123 | 466 | cfg_thr_gap[9] -> nc_row[5]$_DFFE_PN_ |
| hbf_rd_fill | 2 | 1,283 | 530 | dq_ncorr[2] -> pe_ncorr[0]$_DFFE_PP_ |

- Netlists searched for paths from an input to an output: none in core, port, directory and sense unit; the switch has some on purpose (its header
  says why, it is no layout unit of its own), the fill unit only from `ch`, a constant.
- Logic of a channel without memories and decoders: 40,579 um^2 (calculated from the units); four decoders add 43,240 um^2; 16 channels 1.34 mm^2.
- Between the units, `hbf_rd_core` at 32 planes with registers in place of memories and decoders: 785 ps from a static setting
  (cfg_max_lvl[2] -> port[2].u_port.of[0][1000]$_DFFE_PP_), 651 ps between registers; with access and setup time of the kit's placeholder RAM
  (218 and 50 ps) 623 ps out of a memory and 446 ps into one (calculated). Memories at its 0.042 um^2 per bit: 0.38 mm^2 per channel (calculated).

Tests -> `results/hbf_read_tests.json`; lint clean with `-Wall` and the switches of `tb/run.py` for PL_LG 4, 7, 8. Every result carries a check
sum of its sources: `python tb/hbf/run.py stale` lists those to be repeated. The files of the read path are listed in `run.py` (READ).

| Command | Result |
|---|---|
| `DEC=sw SEED=1-10 python tb/hbf/run.py read PL_LG=4` | 260 passed, 0 failed |
| `DEC=sw SEED=1-100 CASE=anything python tb/hbf/run.py read PL_LG=4` | 100 passed, 0 failed |
| `DEC=sw SEED=1-60 CASE=anything python tb/hbf/run.py read PL_LG=4 LST_LG=2` | 60 passed, 0 failed |
| `DEC=sw SEED=1-60 CASE=anything python tb/hbf/run.py read PL_LG=5 BLK_LG=8 TDL=13` | 60 passed, 0 failed |
| `DEC=sw python tb/hbf/run.py read PL_LG=4 LST_LG=2` | 26 passed, 0 failed |
| `DEC=sw python tb/hbf/run.py read PL_LG=5 BLK_LG=8 TDL=13` | 26 passed, 0 failed |
| `python tb/hbf/run.py client BANK_LG=4` | 8 passed, 0 failed |
| `python tb/hbf/run.py latency PL_LG=7` | 1 passed, 0 failed |
| `python tb/hbf/run.py misuse PL_LG=4` | 10 passed, 0 failed |
| `python tb/hbf/run.py nand PL_LG=4` | 6 passed, 0 failed |
| `python tb/hbf/run.py read PL_LG=4` | 26 passed, 0 failed |
| `python tb/hbf/run.py read PL_LG=5` | 26 passed, 0 failed |
| `python tb/hbf/run.py read PL_LG=6` | 26 passed, 0 failed |
| `python tb/hbf/run.py read PL_LG=7` | 26 passed, 0 failed |
| `python tb/hbf/run.py read PL_LG=8` | 26 passed, 0 failed |

Planted bugs: `python tb/hbf/mutate.py` -> `results/hbf_read_bugs.json`: 47 of 47 caught in the state of 24 December. The list has 60 since then; 19 of them have run again, all caught. In the first complete run 5 of 42 were missed. Three
showed gaps in the tests (list of 64 overfilled, copy survives a write, invalidation meets a question): new tests `long_list`,
`forgotten_copies`, and writers that invalidate at random in `anything`. Two changes could not do harm at 16 planes (a pair of beats taken as
present one pair early; latch chosen by the order of the questions) and gave way to stronger ones of the same kind; the reasons stand in the list.
Later additions: refusal and order of shutting in severe throttling, `idle`.

## Assumptions and own choices
- tR, planes per channel and the core-die contract come from the brief; the specification does not publish them.
- A stage above `cfg_max_lvl` is an undefined field (0x3). `cfg_cecc_thr` = 7 turns 0x5 off.
- Pages of retired blocks and pending writes are never kept, every command looks them up again; they may still push out an older page.
- A page takes at most 254 commands at a time; the next ones wait. A port has commands for at most 64 pages under way (128 planes).

## Open points and limits
- A port keeps the order of its commands up to the directory: a third page for a plane, or an ID that is still in use, holds up what
  follows on that port (not the other ports). A host with two pages per plane and one ID per command never sees it.
- The two buffers of a plane are shared: a host that takes no data on one port can keep another port out of the same planes.
- "Erased" (0x7) is what the decoder says: a few words with nearly all ones look the same if marker cells fail, too (`notes_ecc.md`, open
  point 1). The answer is to scramble the data in front of the encoder and behind the decoders.
- 0xA is given for a whole page; giving out the parts that have arrived (5.4.3) and the order of reads and writes are left to part 2.
- A failed page is repeated by the base die as a whole, also when only one of its 64 words was wrong.
- Not built here: scratchpad, CSR/ADMIN (part 2), clock gating, parity on the RAMs, repair. No place and route, no power numbers yet.
- Simulator traps: a loop `q[i] <= q[i-1]` in an always_ff can behave as if blocking when Verilator does not unroll it (write shift registers
  as one vector). An early lint of the whole bench at 128 planes with the real decoders used up the memory of the machine (16 GB): lint with
  `tb/hbf/bch_dec_sw.sv`, and build with `no_inline` for what is there more than once, as `run.py` does.
