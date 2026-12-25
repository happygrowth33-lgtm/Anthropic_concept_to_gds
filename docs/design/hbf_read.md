> **Working paper.** This is the task that was given to the designer of this block: it says what the block was built to do. It is no instruction to the reader.
> `$S` = the designers' scratch folder, which is not in this repository. "l. 2656" = line 2656 of the specification's text (see REVIEW.md).

# Block `hbf` part 1: read path of the HBF base die, one host channel (folder rtl/hbf, tb/hbf)

Read OCP HBF v0.7.0 sections 4.2-4.6, 5.2.4 (tables 8, 10, 11), 5.3, 5.5 (table 12), 5.9.2, 9.2, 11.5 in
`$S/spec/spec.txt` yourself before designing. The base die of one channel sits between four AXI subordinate ports
(behind the UCIe link) and the NAND of the core dies. You build the read path as a real design and the NAND as a model.
A second agent adds writes, CSR/ADMIN commands and the top level after you; leave the hooks listed below.

## Host side (table 11 widths, one clock, 1 GHz)
Four AXI read ports p = 0..3: `ar_valid/ready/id[13:0]/addr[35:0]/len[7:0]/user[8:0]`,
`r_valid/ready/id/data[511:0]/resp[2:0]/last/user[8:0]`. Packed arrays `[3:0][..]`, names as in `rtl/m4_slice.sv`.
RREADY may be low at any time.

Address map of a channel of 32 GiB: page = addr[34:12]; plane = page[PL_LG-1:0]; row = page[22:PL_LG];
addr[35] = 1 is outside the capacity. PL_LG = 7: 128 independently sensing planes per channel (the specification counts
16 banks; what is inside a bank is not published, SK hynix' own study, arXiv 2612.04793, assumes 128 per channel and
tR = 2 us). It must also work for PL_LG 4..8. A NAND block is 1,024 pages of one plane (4 MiB): block-in-plane =
row >> 10, 8,192 blocks per channel; keep the block size a parameter.

Must hold (specification sections in brackets):
- 64-byte single reads and 64-beat bursts that cover one aligned 4 KiB page, both at any time and mixed; other burst
  lengths inside one page work too; a burst that crosses a page gets status 0x3 (5.3.1).
- Two cache buffers of 4 KiB per plane in the base die (NCBB). A read that hits a buffer is served at once and the page
  stays there until a third page of that plane needs the space; the older page is evicted only after every beat asked of
  it so far has been delivered (5.3.1 rules 5-8).
- Sense requests of one plane go to the array strictly in the order they arrived. Different planes are independent.
- Responses of the same AXI ID keep the order of their commands; different IDs may overtake (5.3.1 rule 5). A cheap and
  correct way to guarantee it is enough, but it must not slow down a host that uses a different ID per outstanding
  command. Beats of one burst are in order; beats of different IDs may interleave on a port.
- ARUSER[1:0] = 00 is flash; [2] = batch hint; [5:3] must be 0; [8:6] = read retry stage. Status of every beat in
  RUSER[5:2], additional information in RUSER[8:6], RUSER[1:0] = 00 (tables 8 and 12). RRESP: OKAY, or SLVERR when the
  data is invalid. Codes: 0x0; 0x1 outside capacity or retired block; 0x3 bad user field; 0x4 uncorrectable, refresh
  needed (info 1: read count above threshold, 2: not above); 0x5 corrected but many errors (same info, data valid);
  0x6 retry wanted, the next stage in [8:6]; 0x7 erased page; 0x8 when a block is retired by this very read (hook);
  0x9 temporarily blocked (severe throttling); 0xA pending write (hook).
- Retry in two modes (`cfg_retry_host`): the host repeats the read with the stage it was given, or the base die repeats
  the sense by itself up to `cfg_max_lvl` and answers only then. Uncorrectable at the last stage -> 0x4.
- Batch/regular hint (5.3.2): regular reads may wait up to `cfg_batch_wait` cycles to be scheduled together, batch
  reads never wait. Default 0.
- Light throttling: at least `cfg_thr_gap` cycles between two senses of the channel. Severe throttling (`thr_severe`):
  complete what is in flight, then hold ARREADY low (9.2).
- Read counter hook: every sense pulses `ev_sense` with its block number; lookup `lk_valid, lk_block` ->
  one cycle later `lk_retired, lk_over` (read count above threshold). Tie-offs are in the test bench for now.
- Hooks for the write path: `wr_busy[2**PL_LG]` (plane is being programmed or erased, do not sense), and a lookup of
  pages with a pending write: `pw_page` -> one cycle later `pw_hit`; a hit is answered with 0xA. Writes to a page must
  invalidate its copy in the cache buffers: `inv_valid, inv_page`.

## Core-die side (vendor specific in the specification; this is our contract, fixed)
Two core-die channels c = 0, 1 (section 4.6: "each host channel may be connected to two Core die channels"); plane p is on
channel p[0]. One clock, 1 GHz.
- Command: `nc_valid[c], nc_ready[c], nc_op[c][2:0], nc_plane[c][PL_LG-1:0], nc_row[c][22-PL_LG:0], nc_lvl[c][2:0]`.
  ops: 0 SENSE (array -> sense latch, takes tR; the latch is copied to the plane's I/O latch as soon as that is free),
  1 PROG (I/O latch -> array, tPROG), 2 ERASE (block of `nc_row`, tERS), 3 DROP (free the I/O latch).
  A plane accepts the next SENSE while its I/O latch is still being read, as cache read of real NAND.
- Status, one bit per plane: `np_data` (the I/O latch holds a sensed page), `np_idle` (array idle and sense latch empty),
  `np_fail` (last program or erase failed).
- Data out: `nd_valid[c], nd_plane[c], nd_beat[c][4:0], nd_free[c]` asks for 128 + 16 bytes (code words 2*beat and
  2*beat+1 of 576 bits) and optionally frees the latch; answer after a fixed latency TDL (parameter, 8 cycles):
  `nq_valid[c], nq_data[c][1151:0]`. No back-pressure: reserve room before asking.
  256 bytes of payload per ns for the two channels, against 192 needed at the host.
- Data in for programs: `ni_valid[c], ni_plane[c], ni_beat[c][4:0], ni_data[c][1151:0]`.
The model `tb/hbf/nand_model.sv` implements the whole contract, also PROG, ERASE and data in, with timing inputs in ns
(`cfg_tr`, `cfg_tr_blk`, `cfg_tr_wl` as in `tb/hbf_ch_model.sv`, `cfg_tprog`, `cfg_ters`), and:
- data: erased cells read 1; programmed pages hold what was programmed; pages never programmed in the simulation read a
  known pattern, or `$readmemh` data (64-byte words, as `tb/hbf_ch_model.sv` with `+mem=`), encoded by the model's own
  implementation of the code (see `ecc.md`: polynomial, bit order);
- raw bit errors at rate `cfg_rber` (per 2**32 cells), independent per read; a share `cfg_shift_pm` of pages whose read
  level has moved: they come back uncorrectable at every level except the one derived from a hash of the page;
  `cfg_bad_page`: never correctable;
- assertions for every misuse: SENSE on a busy plane, program out of order or on a page that is not erased, data asked
  from an empty latch, two commands at once, latch overwritten.

## Error correction
`rtl/hbf_ecc/bch_dec.sv` is being written at the same time by another agent to `docs/design/ecc.md`. Instantiate it
through a wrapper with this interface: in `v, tag, code[575:0]`; out `v, tag, data[511:0], ncorr[2:0], uecc, erased`;
fixed latency parameter. Until it exists use a behavioural stand-in under `tb/hbf/` with the same latency; switch to the real
one when it is there and rerun everything.

## Performance to prove (with a token bucket of 192 bytes per ns over the four R ports in the bench, the SG3 link)
- 4 KiB interleave over the four ports, 64-beat bursts, two pages outstanding per plane, 128 planes, tR 2 us: at least
  191 GB/s sustained; tR 3 us: at least 99 % of planes x 4 KiB / tR (174.8 GB/s); 16 planes with 250/350/5,000 ns
  same-word-line/same-block/other: report. 64 single reads per page instead of bursts: report (16,384 outstanding).
- Unloaded read: time from AR to the first and to the last beat beyond tR; aim below 150 ns to the last beat.
- The real client: replace the channel model of `tb/tb_channel.sv` by your read path plus the NAND model and run
  the four `hbf_rd_lane` against it with the page streams of `tb/test_bandwidth.py` (layouts `stripe`, `m4_128_sorted`,
  `m4_1_random`). Same numbers as the behavioural model, or explain the difference.
-> `results/hbf_read_bandwidth.json`

Buffers: 2 x 128 x 4 KiB = 1 MiB per channel, 16 MiB per stack. Organise it so that two core-die channels can
write 128 bytes each and the four ports can read 64 bytes each per cycle; say how many RAM macros of which shape.
Partition the logic so that no module has to see all planes in one cycle at 1 GHz without pipelining; 128-entry arbiters
need a tree. Synthesis of the modules without RAMs: area, period, worst path.

Deliver: `rtl/hbf/*.sv` with the top of the read path `hbf_rd_core.sv`, `tb/hbf/nand_model.sv`, benches, tests, results, notes.
