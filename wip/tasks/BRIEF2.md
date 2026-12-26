# Second building round: the blocks that connect everything (26 December 2026, 16:00 UTC)
Read `BRIEF.md` first (what the owner asked for, rules of files and machine, style, definition of done, interfaces), then `RESTART.md` points 5 and 6 (one job at a time, how to stop a process). Both hold, with the changes on this page.

## 1. Aim
The first round has built mesh, controller, DMA and the small processor of the base die, each with its own bench. Now come the blocks between them: memory node and end (pair `mem`), control and output of an attention tile (`tile`), adapter of the expert engine and ring link (`eng`), vector tile, first version (`vec`).
Since 16:25 UTC two more pairs work: `top` (the small compute die that joins all of it, with stand-ins for what is missing) and `brg` (bridge to the other compute die and host link); `hbm` (controller that reads single words) since 16:06.
When all of it is there, one small compute die really runs (soc.md section 18): a program on the RISC-V core reads a step table and plays layers of two small models through the existing circuits: weights from flash, HBM as a model, attention tiles, expert engine, over the network, every tile on its own clock phase, every written byte equal to the reference. Everything that you build has to fit into that.

## 2. What stands (unfinished files: branch `work/cpu-mesh-dma`, page `WIP.md` there)
- **Mesh:** complete and lint clean: `mesh_node` (two routers, eight ports, socket), `mesh_end` (node at the edge without a router; `o_ready` = 1 for a unit with a place for every word), `ss_port`, `gray_port`, `beat_pack`/`beat_unpack` (7 words in 8 beats). 200.0 GB/s for each of the 16 memory ports of a half at once. What comes out of the mesh cannot be stopped: a place is reserved before something is asked for (soc.md 5.5).
  `docs/design/mesh.md`. A second engineer looks at it until 17:20 UTC.
- **Fields of packets and records** have one source, `studies/soc_arch/records.py` (it writes `rtl/soc/soc_rec_pkg.sv`). Never write a field position by hand.
- **Controller:** Ibex with `pkt_if`; its program plays step tables, about 100 cycles of 2 ns per record. Head of a table: `table_t` in `sw/ctl/ctl.h`; small test tables: `tb/soc/ctl/tables.py`; fast model with the real program: `tb/soc/ctl/fw_virt.py` (seconds, needs no place).
- **DMA:** `chan_port` stands between a channel strip and its HBM port (`chan_mem`: strip first, copies after; one more client = one more `chan_mem` behind the other). Its page `docs/design/dma.md`. The store of the down results is not connected yet.
- **Step tables and reference:** `tools/soc/{soc_ref.py, mktable.py, mkchip.py, check_chip.py}`, `tb/soc/ref/`. Faults in the tables of the real models are being repaired until 17:15 UTC; the small models are right today.

## 3. Your work copy
- `$S/dbg/soc/<mem|tile|eng|vec>`: main of 15:43 UTC plus the files of the first round. Results, layouts and pictures are in `$P`. Work folder `$S/dbg/soc/work_<name>/`.
- **Newer files of the first round:** `python3 $S/dbg/soc/sync2.py <name> [write]` takes over what others have changed and leaves alone what you have changed. The branch is saved about once an hour; do it at 17:30 UTC and before your last tests, and say in the mail file which state you took.
- The bound for a late flash channel (`cfg_ahead`, `gn_i`, `gn_o` in `expert_engine`) is not in your copy; it is being tested and comes later without a change of your side.
- Owners in `rtl/soc/`: `mem_*` pair mem; `tile_*` pair tile; `eng_adapter*`, `ring_link*` and additions to `chan_mem.sv` pair eng; `vec_*` and `sw/vec/` pair vec. A change in anybody else's file: as a patch in your work folder, with a line in the mail file.

## 4. Decided or found since the plan was written
a. **Result ports of an attention tile:** two today; eight, four or two is the owner's decision (asked today). Everything takes `NR` as a parameter.
b. **HBM reads whole blocks of 4 KiB** on port K. Pieces of 512 bytes (step 16) come later; requests carry the mask of the pieces from the start (sheet of `mem`).
c. **Clock crossings:** until 14:26 UTC the switch that lets a synchroniser see a late bit one cycle later (`SOC_CDC_RANDOM`, `rtl/soc/soc_sync.sv`) did nothing, and every bench was green. So: every bench with two clocks sets it, uses only `soc_sync` for crossings, and shows once that a planted fault which only late bits can reveal (a binary instead of a Gray pointer) is found.
d. **No order for a page before the links are up.** The run of both dies stood still because the engine ordered pages while its own link end was still in reset: it says "ready" there and forgets what it takes. Whoever hands layers or copies to the engine waits for "links up".
e. **Core settings:** Ibex unmodified, RV32MFast, BranchTargetALU 0, WritebackStage 0. The pair 0/1 is forbidden (wrong jump behind an open load).
f. **A lost link** needs a reset of the whole engine of that stack until the repair is in (owner's decision).
g. DMA and strip are reset together. A window for writes opens only when the flash has nothing left to read (QUIET).

## 5. Interfaces between the pairs
- The port lists at the end of soc.md section 17 are the start. **Common mail file for everything that touches another pair: `$S/dbg/soc/mail/round2.md`** (append only, `date -u` + who + text). Whoever has to change a line of the list writes the old line, the new one and the reason there; it holds when the other side has answered or 20 minutes have passed.
- Joints: `mem_end` <-> `ring_link` (hw_*, hr_*, hd_* and the count of writes before a read): pairs mem and eng agree on it first of all. `tile_ctl`/`tile_out`, `eng_adapter`, `vec_tile` <-> socket of a `mesh_node`: soc.md 5.3, 5.5 and `mesh_pkg`. Counters and ADD: every unit has 64, value 8 bits.
- `clk` and `rst_n` of a unit are those of its node (`rst_no`).

**Decisions D1 to D10 (26 December, 16:15 UTC) stand in `mail/round2.md`** and count more than the text of soc.md: sender and form of the CHO packets, ACK from the other die, when a tile gives a record back, when a copy has ended, form of the copy lists, `lasts` with 8 bits.

## 6. Machine and time
- Now 4 processors carry the last tests of the first round. **Until 17:20 UTC: write, read, lint, small Python and simulations below 20 seconds, no builds of the product size, no synthesis.** From 17:20 on every pair has one place of its own in the queue (`$S/dbg/slot <command>`, places 11 to 15; 17 and 18 for `top` and `brg` from 17:45 UTC on; opened by the clock; the command or the folder must contain `/dbg/soc/work_<name>/` or `/dbg/soc/<name>/`). You may put a job into the queue earlier; it then waits.
- One job at a time for each pair, designer and checker share the place: say in the mail file who goes next. `JOBS=1`, at most 3 GB, containers `--cpus 1` with names `soc_<name>_*`. At most 300 MB of disk for each pair: the disk has 6 GB left for everybody.
- Before you stop a process: read its command line (`tr '\0' ' ' < /proc/<number>/cmdline`), the number must not be empty, it must lie in your folder. This afternoon the whole machine went down because of that.
- **Timetable:** port lists with their timing rules 16:50, lint of a first complete version 17:20, first milestone of your sheet 18:15, everything of BRIEF.md section 6 as far as it goes 20:15, report **20:30 UTC** (`brg` 21:00, `top` 22:00; their milestones stand in their sheets). The order that counts: right data in the joined test, then rates, then planted faults, then synthesis, then more seeds.

## 7. Report
Form of BRIEF.md section 8, at most 1,200 words, written to `$S/dbg/soc/work_<name>/<DESIGN|CHECK>_REPORT.md` and given as your final answer. Every number with its log. A clear "not done" with its command is worth more than a guess. md5 of the RTL files that the final tests ran with.
