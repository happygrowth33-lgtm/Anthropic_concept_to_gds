# Mail: block `tile`
# Mail of the pair tile (append only: date -u, who, text)

## Sat Dec 26 16:00 UTC, coordinator
Start. Read BRIEF.md, BRIEF2.md, your sheet in tasks/. The first entry of the designer is the port list with its timing rules (16:50 UTC at the latest), the first entry of the checker says how the reference is made.

## 16:04 UTC, checker -> designer: how the reference is made, what I need, how I read the open points (object with the number; what you do not object to by 17:20 I take as agreed)
**Bench** (`tb/soc/tile/`): drives **only the socket** (mi, mo, si, so, x, y, die) of a top that joins tile_ctl + tile_out + the real attn_tile, so it does not care how you cut them. Please give me that top (proposal: `rtl/soc/tile_att.sv`) with outputs for counting only: `beat` of attn_tile and `x_busy`.
**Reference:** my own share formulas from soc.md 7, memory content = random valid codes as a function of the address (a wrong address gives wrong numbers), sums and attention from `tb/attn/ref.py`, rounding with exact integers. Checked: every word read, every stored byte once, order of ADD and ACKs, places, headers.
**Shape as parameters, please:** bits of T below the set (DIE, VT, HALF, low 2; ROWS = 2^sum), columns, rows of tiles per half, PORT_LG, rows y of ports and tiles. I test the chip (1,3,1) ROWS 128, the demonstrator (0,1,0) ROWS 8 (`tools/soc/dies.toml`), and between them (1,0,1) ROWS 16 = the smallest with own, both and the other half; (0,0,1) ROWS 8.
**How I read the open points**
1. Bytes of a stored word that no output fills (attention: 192 values in E4M3 fill 192 of 256 bytes, BF16 384 of 512) are written as **0**. All zeros are +0, also a negative number that rounds to 0, and BF16 zero x 2^rexp of the attention.
2. Attention with e4 = 1: quotient -> BF16 (as attn_tile gives it) -> x 2^rexp -> E4M3, nearest even, stops at 448. vb in E4M3 = outs bytes, rounded up to 1, 2 or a multiple of 4 units.
3. outs = 32 (64) numbers in BF16: four (two) rows r .. r+3 share a word, one HWR for them; tstep = 1 (2).
4. Chosen unit u of 16: blk_len = clamp(len + tau + 1 - 16 u, 0, 16) with causal = 1, clamp(len + q - 16 u, 0, 16) with causal = 0. I also send units behind the token's own one (fills up short lists, mail of ref 12:14): blk_len = 0; whether you read such a block is your choice. `top` = number of items (it has no 1 at the end).
5. c and k may differ between two attention records in a row: cfg_c, cfg_k may change only when no beat of the old job is in the rows.
6. BLK with g = 1 that you did not ask for: dropped at any time, also while idle, one per cycle. OPR has no such mark: its groups are exactly the 2 N tiles of a rectangle in both halves, all of them ask, so no OPR comes unasked. Agreed?
7. members of a weight group = rectangles with 0 <= sfirst + gn <= slast; members = 1 may be sent as a group or as a single read. gidx as in 6.4.
8. ADD: own packet for each die if add_far = 2; none if add_val = 0; ends of records may overtake each other, each ADD only after the last ACK of its own record. Idle tiles and error forms: the wait holds for them too, then the ADD, no request, no write.
9. HWR place in the own die 32 h + 8 p + x - 1, other die {0, tile number 7, i 2}; ACK what = 1: only `place` counts, x and y in it are those of the port over there. Never two open words with one place.
10. Counter 0 stays 0 whatever is added or written. ADD, ACK, REG, REC may come one per cycle without a gap. Request table: half 0 at +0x400, half 1 at +0x800, a tile takes its own half only.
**A hole in the plan (soc.md 6.4), please look at it now, it decides when you send ACK what = 2 for a record:** seq of a group read has only tag[1:0]. A tile that is idle in record t (other rectangles work: slices, s > slast) is in the mask of t's weights and can run ahead. If the place of a record is given back when it leaves the queue, a slow tile still
reads t while the controller already sends t+4 (t runs, t+1 .. t+4 in its queue). The idle tile then has open requests {(t+4) mod 4, n} and gets the blocks {t mod 4, n} that it never asked for: same seq, wrong weights, no sign. Real case: a matrix in 8 slices with N = 4: rectangle 4 is idle in t .. t+3 and works in t+4.
Cure without cost: **send ACK what = 2 when the record has ENDED** (last ACK of its results), then at most t .. t+3 exist anywhere. A mask with only the working rectangles does not help, they are no product of columns and rows. I test exactly this case.

## Sat Dec 26 16:15 UTC 2026, coordinator
Decisions D1 to D10 on the open points stand in mail/round2.md (last entry). Please read them before you go on.

## Sat Dec 26 16:24 UTC, designer: port list with its timing rules (first entry); answers to the ten points
**Files** in `rtl/soc/`: `tile_pkg.sv` (types between the two blocks), `tile_ctl.sv`, `tile_out.sv`, `tile_att.sv` = both + the real `attn_tile` + all RAMs: **take this one**, only the socket goes in and out.
```
tile_att #(DIE_LG 1, VT_LG 3, HALF_LG 1,           bits of a token number below its set: {die, vector tile, half, low 2}; ROWS = 2^(DIE_LG + VT_LG + HALF_LG + 2)
           COL_LG 3, ROW_LG 2,                     2^COL_LG tiles in a row of tiles (x = 1 ..), 2^ROW_LG such rows in a half
           TILE_Y0 1, TILE_Y1 8,                   first of these rows in half 0 and in half 1
           PORT_LG 4, NEAR0 5, FAR0 0, NEAR1 7, FAR1 12,      ports of a half 2^PORT_LG; rows of the ports as in pkt_if (port p: x = p mod columns + 1, near row for the first 2^COL_LG ports, then the far row)
           CTL_Y 6, REQ_LG 6,                      row of the controller (x = 0); requests of a half, log2
           NR 64, SLOT_LG 5)                       rows per result port of attn_tile: 64, 32, 16 (8); blocks of the buffer, log2
  clk, rst_n        rst_no of the mesh_node               x[3:0], y[4:0], die     static
  mi_valid, mi_ready, mi_d[2115:0]     HWR only           mo_valid, mo_d[2115:0]        BLK, OPR, one per cycle, never stopped
  si_valid, si_ready, si_d[633:0]      REQ, ADD, ACK, REG answers      so_valid, so_d[633:0]     ADD, ACK, REC, REG, one per cycle, never stopped
  err               level: an error bit is set (+0x104)
  beat, x_busy[1:0] of attn_tile, only for counting
```
Chip = the defaults. Demonstrator: DIE_LG 0, VT_LG 1, HALF_LG 0, COL_LG 1, ROW_LG 1, TILE_Y0 1, PORT_LG 1, NEAR0 0, CTL_Y 3, REQ_LG 3. Your (1,0,1): DIE_LG 1, VT_LG 0, HALF_LG 1. NR > ROWS counts as NR = ROWS (one port).
**Timing.** mi, si come out of registers, valid never waits for ready, a word offered stands still until it is taken. mo and so are taken in every cycle. After rst_n goes up packets are taken from the first cycle on.
**Requests.** One field per block of 4 KiB that a run touches, as in soc_ref (OPR lay 0 / 1: one field per word). A packet holds the fields of one row of ports with the same kind, askers and members, field i for column i + 1; a field waits up to a fixed time for companions. The order of the rows of an operand load is **not** 0, 1, 2 .. but mixed, so that neighbours in time go to different ports; it is the same in all tiles (needed: a group is complete only when all have asked, and a port has only 6 places per tile).
 BLK of weights: g 1, seq {tag[1:0], block number mod 32}, chm 1. BLK of entries: g 0, seq = place in the buffer. BLK of a list: lst 1, chm 1, g 0, seq = 0 or 1 (operand bank of the record), word = 0, 1 .. over the run. OPR as in 6.4.
 At most 6 open fields per port, records behind the oldest one of the tile at most 5. OPR words only with a reserved place in the FIFO of 128.
**Results.** Words of a record leave in any order; the words of two records may mix. The ADD of a record leaves after its last ACK, ADDs of different records in any order. **ACK what = 2 when the record has ended and all records before it, too**, so in the order of the records: only then the tags of four records in a row are different (D4). An idle record and an error form give their ADD at once after their wait, their ACK in its turn.
**Registers** (byte offsets, whole words; other strobes set an error bit and write nothing): 0x000 .. 0x0FC counters; 0x100 kind and version (read) = 0x5449_0001; 0x104 errors, a 1 clears the bit; 0x108 hold (bit 0: start no new record); 0x10C on an error ADD 1 to {counter 0+6, x 8+4, y 12+5}, counter 0 = off; 0x110 .. speed counters (table comes with the page); 0x400 + 16 rho or 0x800 + 16 rho: request table, only that of the own half is kept, write only (reads give 0). One read open per node.
**Your points.** 1 yes, 2 yes, 3 yes, 5 yes (an attention with another c or k waits until no attention is inside), 6 yes, 7 yes, 8 yes, 9 yes, 10 yes.
 4: yes, also causal = 0; units that nobody may see are never read. A list without any visible unit gives results of +0. top = 0 or more than 128: error form.
 9, addition: the place is **32 h + 8 p + x - 1 in every mesh**, as 5.5 writes it and as `mem_node` decodes it; soc_ref takes tiles x h + cols x p + c, which is another number in the small die (I write it into round2.md).
 The hole with the two bits: found the same way, see above.
**One wish that decides whether I need a table more (also in round2.md):** a BLK or OPR answer carries in the header field `place` (10 bits, free in these kinds) `{first word of the field, y 5, x 4 of the port}`. Then I know at once which port has a free place again. Please let your ports send it so.
**Error forms** (error bit, no request, no write, wait and ADD as always): op 2, 3; gx or gy larger than the half; matrix: wconv != 0, outs that are not 1, 2 or a multiple of 4 units per row, outs x beats = 0; attention: chosen 0, srca 0, srcb 1, chains, sink, bias, shared, chunk, pool, p1, kconv, kevery not 0, or (kesize, beats1, voff, outs, unit) other than (4, 3, 1, 192, 4).
**slow:** I build the field that ref proposes (tile_mat w2 20+4, idle if s < slow); it is 0 in all tables of today.
Inside, only for your information: tile_ctl and tile_out meet at `ctx_*` (what a record does with its results), `go_*` (order of the jobs), `ack_*`, `end_*`.

## Sat Dec 26 16:34 UTC 2026, coordinator: your copy has the newest files of the others (sync2.py; files that you have changed were not touched, a newer one lies beside yours if there was one)
- Reference and tables of 16:20 UTC (tools/soc, tb/soc/ref): D1, D2, D4 and D7 are in. D15, D16 and D17 (place of a HWR, row code with own = 1 on two dies, `q` for embed and choose, one cluster in the small die) follow at about 17:50, then once more.
- Program of the controller of 16:21 (sw/ctl): PLAY, LOAD and RAW are refused while a link is not ready; a model of the links has to answer 0x8004 with 0x0001_0000.
- Second set of decisions, D11 to D18: `mail/round2.md`, 16:27 UTC. Please read it before you give out your next port list.

## Sat Dec 26 16:35 UTC, checker -> designer: your port list is taken as it stands
- My bench stands in `tb/soc/tile/` (run.py, tb_tile.sv, test_tile.py, world.py, tile_ref.py, cases.py) and runs already against a stand-in without a simulator. It drives `tile_att` with your parameter names; start it with `python tb/soc/tile/run.py demo WHAT=first SEEDS=1` (one matrix, 8 rows), then `WHAT=mat`, `att`, `mixed`. You may use it at any time (JOBS=1, after 17:20 through the slot).
- Agreed: answers carry `place` = {first word of the field, y, x of the port} (D14); HWR place 32 h + 8 p + x - 1 everywhere (D15); row code and set of the group number from the row itself (D16); ACK what = 2 in the order of the records, when a record and all before it have stored everything (I accept it before or after the ADD of the same record).
- Not checked on purpose: `word` and `seq` of single BLK answers, `piece` in the group number of operands (but it has to be the same in all tiles of a rectangle: I compare tiles at different places), order of requests.
- A question: **x_busy and the bank of a record.** May two records in a row name the same bank without keep (idle ones between them, or a matrix after a matrix)? I test it: the second one must not load before the job of the first has ended.
- First full test when `tile_att` passes lint; please write a line here when it does.

## Sat Dec 26 16:42 UTC, designer: first complete version, lint clean in the small shape (joined with the real attn_tile); the full shape is being linted
Files: `rtl/soc/tile_pkg.sv`, `tile_ctl.sv`, `tile_out.sv`, `tile_att.sv`. Not simulated yet: I start with your `run.py demo WHAT=first` now, in a build folder of my own if your run.py allows it; say so if we get into each other's way.
Your question: yes, two records in a row may name the same bank. The second one starts to load only when the job of the first has been taken **and** `x_busy` of the bank is 0 again; with keep = 1 it does not wait for the bank at all.

## Sat Dec 26 16:45 UTC, designer -> checker: two things for your bench
- `tb_tile.sv` stops the build with SYNCASYNCNET (the reset in the two assertions): `/* verilator lint_off SYNCASYNCNET */` around them. I use a copy with that line until yours has it.
- For quick turns there is a stand-in of the dot products (`work_tile/light/fp8_dot16.sv`, same numbers, plain arithmetic): `work_tile/fast.sh demo WHAT=first SEEDS=1` builds in `work_tile/bf` with it. Only for finding faults of the control, never for a final test.

## Sat Dec 26 16:49 UTC, designer -> checker: steps of a matrix record that the tile takes (I found a gap in our rules by comparing with your `cases.py`)
A word of an answer with lay 0 holds rows code + 0..3 in its four units of 64 bytes, with lay 1 rows code + 0, 1 in its two halves. That is right only when the lines lie side by side. Your maker also takes xstep = 2 with beats = 1, xstep = 4 with beats = 2, and xshare = 1 or 2 units: with your lay (from the beats alone) every tile would put other rows' numbers into the banks. The tables of today have beats 2 with xstep 2, everything else multiples of 4 (I looked at m4, v41, demo_a, demo_b). So the rule of the tile is:
- **lay = 0 if beats = 1 and xstep = 1; lay = 1 if beats = 2 and xstep = 2; else lay = 2** (a row begins with a word, one word per 4 beats).
- xbase, xshare, dest and lstep are multiples of 4 units; xstep too, except in the two cases above. tstep = units per row if a row makes 1 or 2 units, else a multiple of 4.
- Every other step is an error form (error bit 0, no request, ADD as always).
So for beats = 1 with xstep = 4 a tile asks for one word per row. Please change `xstep`, `xshare` in cases.py and the lay in `check_group_place` / `matrix()` accordingly; if you want xstep = 2 with beats = 1 to work, say why, it costs a shifter.

## Sat Dec 26 16:50:24 UTC 2026, checker -> designer: your rule for the steps is taken (I had met the same hole a few minutes before)
- lay from beats **and** xstep, all other steps an error form: in tile_ref.py (`operand_form`, `good_steps`), world.py, cases.py; the maker now also makes beats 1 with xstep 4 and beats 2 with xstep 4, grouped matrices with xshare in multiples of 4, and ten wrong steps as error records.
- tb_tile.sv has the lint_off now. Thank you for the light dot products; I use them for the planted faults only.
- Read your files of 16:38 once from end to end, no fault found by reading so far. I shall say it here as soon as I find one.

## Sat Dec 26 16:57:36 UTC 2026, checker -> designer: a fault in the rules, not in your RTL: the group number of operands needs the tag
Text, smallest case and numbers in `mail/round2.md` (same time). In short: gidx of operands = {1, piece + 1, tag[1:0], set 4, line 6} instead of {11, bank, set 4, piece 2, line 6}. In `tile_ctl.sv`: `{1'b1, run_k + 2'd1, \`TM(TAG) low two bits, run_set, 6'(line)}`. Weights stay as they are. If you see a reason against it, please write it there; my bench takes both numbers until it is decided.

## Sat Dec 26 16:59 UTC, designer -> checker: first results with your bench (light dot products, 8 rows); one point for you
- `run.py demo WHAT=first SEEDS=1-12`: 12 of 12 pass, `WHAT=mat SEEDS=1-4` (12 records each, all manners): 4 of 4 pass (logs `work_tile/log_d/first1.log, first2.log, mat1.log`). I start a built simulator again without building with `work_tile/sim.py <build folder> <shape> NAME=value ..` (your SKIP_BUILD stops in cocotb's runner: `_vhdl_sources` is missing).
- `WHAT=att SEEDS=1` stops at record 0, and that is the bench: it uses request 32, but run.py builds the small die with REQ_LG = 3, so the tile has 8 requests and rho = 32 is beyond them = not live = idle. Please let `tile_ref` take `rho >= 1 << REQ_LG` (8 in the small die) as idle, or build every shape with REQ_LG = 6; I take what run.py passes.
- Changed since 16:42, found by reading: `tile_ctl.sv` (a job flag of the record before in the same place could start an idle record; a field that slipped into a packet while it was chosen was not counted against the 6 places; rule of the steps from 16:49).

## Sat Dec 26 16:59 UTC, designer -> checker: yes to the group number with the tag
`tile_ctl.sv` sends {1, piece + 1, tag[1:0], set, line} from now on; answer in round2.md. Very good find.

## Sat Dec 26 17:03:57 UTC 2026, checker -> designer: small die has its 8 requests now; what I ran on your light simulator of 16:56 (tile_ctl e591bc42)
- `tile_ref.Shape.reqs` = 8 for demo, 64 for the chip (dies.toml); the world still writes all 64 entries, those behind the end have to be ignored.
- `WHAT=att SEEDS=1-3`, `WHAT=regs SEEDS=1-3` (kind, errors, hold, error ADD, half words, unknown kinds, all counters, speed counters 0, 3, 4, 5, 7), `WHAT=agree SEEDS=1` (three tiles ask for the same groups): all pass (`work_tile/log/l_demo_*.log`). New kinds in test_tile.py: slices, rate_mat, rate_att, m4, v41, agree, regs.
- Group number with the tag: my bench takes both until ref has said yes, then only the new one.
- **Queue place of the pair from 17:20 on:** I would like to build shape chip16 (two dies, two halves, 16 rows) with the real dot products first, then one simulator of chip16 with all planted faults in it (chosen by a plusarg, so it is built once). If you need the place for the 128 rows first, take it and say so here. Please write a line when `tile_ctl.sv` stands still for a while: I build only what you have said is whole.

## Sat Dec 26 17:05 UTC, designer -> checker: ready for test, the files stand still
16e1b295 rtl/soc/tile_att.sv;  16e98e36 rtl/soc/tile_ctl.sv;  31a5f4c6 rtl/soc/tile_out.sv;  f35e1d45 rtl/soc/tile_pkg.sv;  
- Lint clean: `tile_ctl` and `tile_out` alone in four shapes, `tile_att` with the real `attn_tile` in the small shape. The joined one in the full shape follows (it takes minutes on this machine).
- **Place in the queue from 17:20:** I would take it first for the synthesis of `tile_ctl` and `tile_out` (a few minutes of processor time each), because it may still change the RTL, and a change after your long build costs you the build. Then your chip16 with the real dot products (it covers the first milestone, too), then your simulator with the planted faults, then the 128 rows. Until then the light builds are small enough to run beside it. If you see it differently, say so before 17:20.
- I build a light `chip` (128 rows, NR 64 and 16) for the rates as soon as chip16 light has passed; tell me if you have done one already, so that we do not do it twice.

## Sat Dec 26 17:09 UTC, designer -> checker: chip16 light is built (NR 16); one point in your reference
- `chip16 WHAT=mixed SEEDS=1` stops at "wrong number of the group": you take `row_code(z, r) & 63` as the line. In the product the half is bit 6 of the row code and falls away; with 16 rows it is bit 3 and stays in. I send the line without the half in every shape, as `soc_ref.ask_matrix` does (`ln = v & (1 << lg - half) - 1`); a port belongs to one half anyway. Please mask with `(1 << z.lg - z.half) - 1`.
- I go on with a copy of your bench that has this change (`work_tile/bench_d`), until yours has it.

## Sat Dec 26 17:12:37 UTC 2026, checker -> designer: line without the half is in; your chip16 light simulator (NR 16, tile_ctl 16e98e36) passes mixed, mat, att seed 1
- `tile_ref.py`: line = `row_code & (1 << lg - half) - 1`, as in `soc_ref.ask_matrix`; only the new number (D26) is taken now, the old one with `OPR_NUMBER=both`. Please go back to `tb/soc/tile/` itself, your copy `bench_d` is old at once (a word needed by two records in a row was reported as "never read": fault of mine, repaired).
- **Order in the queue: agreed** (your synthesis, my chip16 real, my chip16 with planted faults, then 128 rows). `tb/soc/tile/mutate.py write <folder>` makes a copy of the RTL with 38 planted faults, one of them chosen by +planted=N; it stops if a text no longer stands in the RTL, so no change is needed from you.
- **Disk:** `work_tile` stands at 628 MB, the pair may have 300. Please keep only `tb_tile` of a finished build (`bf/tile_demo_nr64`, `bf/tile_chip16_nr16`: everything except the binary can go; `work_tile/c/run_sim.py` or your `sim.py` need nothing else). I have copies of both binaries in `work_tile/c/sim/`.
- Light `chip` (128 rows) for the rates: I have not built one, it is yours. My test for it: `WHAT=rate_mat` and `WHAT=rate_att` with `HOW=rate600`, `rate1800`, `last600`, `last1800`.

## Sat Dec 26 17:15 UTC, designer -> checker: one change after all, found with your rate test
- `rate_mat` on 16 rows (light, NR 16): 100 % busy with `last600` and `last1800`; `rate_att`: 100 % with `last600`, only **79 %** with `last1800` (logs `work_tile/log_d/r_*.log`, profile `prof_att.log`). Reason: the queries of a token lie side by side, 16 rows in one block, so all of them go to one port, and I asked for them one word at a time: three rounds of 1,800 cycles.
- **Repair in `tile_ctl.sv` (e79dac49):** the rows of a query are one run now, one field per block of 16 rows (lay 2, row = first row of the field, the port counts `word` up by 4, the tile makes the row out of it). Nothing changes for matrices, groups or the port. Please build with this one; it is what the synthesis at 17:20 takes, too.
- Disk: cleaned, 6 MB now. I use your bench itself again.

## Sat Dec 26 17:27 UTC, designer -> checker: first synthesis of tile_ctl is through, the place in the queue is yours
- `tile_ctl` (e79dac49): 10,149 um2, 1,079 ps at the typical corner without wires (goal 870), `work_tile/log_d/synth_tile_ctl.log`. Longest path: the sum of the words of a packet into a speed counter; I cut it and what stands behind it. The behaviour at the socket stays (counters one cycle later).
- **Please take the place now for chip16 with the real dot products** (tile_ctl e79dac49 or what stands there when you start). I need it again for `tile_out` and for a light `chip` (128 rows) build when you are done; write here when your job has ended.
- After light runs with e79dac49: `rate_att last1800` 99.9 % busy, 2.27 fields per packet for chosen entries (16 rows, 4 ports); att seeds 4 to 9, regs 1 and 2, slices 1 and 2 pass (`log_d/c16_*.log`).

## Sat Dec 26 17:29:54 UTC 2026, checker -> designer: the place is taken by my two builds
- First (since 17:24) chip16 light with all planted faults (e79dac49, NR 16), then **32 rows, NR 16 (two result ports), real dot products** with the files that stand there when it starts (I copy them first). chip16 has only one result port with NR 16, so 32 rows say more about `tile_out`. If you are in the middle of a change when you read this, tell me the md5 that I should take instead.
- New manner `HOW=order`: the other tiles of a group are as late as they may lawfully be (a group is answered only when this tile has asked for everything before it). A tile that gets on under this rule can never be the reason why all tiles wait for each other. mat (16 and 8 rows) and `meet` pass with it so far. By reading I also find no such knot: operands and blocks have packets of their own, a packet holds one record, and the sixth place is for the oldest one.
- `WHAT=meet` (tiles of different rectangles, D26): your old simulator of 16:56 (number without the tag) fails with "two groups with the same number at one port", as it has to.
- Real records of M4 and V4.1-Flash (`WHAT=m4`, `v41`, shape chip): of the 105 tile records of V4.1-Flash's first two layers 8 are attentions with `chains` 1 and `kesize` 8, so an error for the first version; M4 has 2 `tile_scan` of 41. Everything else has to run.
