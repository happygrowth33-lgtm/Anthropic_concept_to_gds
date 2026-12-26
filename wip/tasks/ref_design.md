# Task: designer of the step tables and of the reference for the small compute die
Work copy `$S/dbg/soc/ref`, work folder `$S/dbg/soc/work_ref`, mail file `$S/dbg/soc/mail/ref.md`. A checker works beside you from the first minute (`tb/soc/ref/`). This is Python work: no simulator builds, keep every run under about a minute, no place in the queue needed unless you use more than 1 GB.

Read first: soc.md sections 6.1 to 6.4, 7, 8, 9, 10, 11.1, 14, 17 (row 1), 18; `studies/soc_arch/{records,cover,cover_one,demo,play,addr,route}.py`; `docs/design/ctl.md` and `sw/ctl/ctl.h` in `$S/dbg/soc/ctl`; `tb/attn/ref.py` (exact arithmetic of the attention tile), `tb/engine/ref_engine.py` and `tb/m4.py` (expert engine), `tb/vec/` (norm, rotation, router, block choice), `docs/design/common.md`.

Build in `tools/soc/` (one page `docs/design/tables.md`):
1. **`mktable.py`**: from a model file (TOML, format in `studies/soc_arch/models/`) and the size of a die (CHIP = the product, DEMO = the small one of section 18; both as data, not as code) it makes: the memory plan (where every region lies, from which record to which it lives), waves, shares and slices, counters, the step table with its entries of 128 bytes, the raw set-up packets, the constants of the expert engine,
   the lists for the attention, the arguments of the vector programs; the image in exactly the form that the firmware reads (`table_t`). No loops or conditions in the table: everything is written out, only the four patches of an entry change from step to step.
2. **`soc_ref.py`**: plays such a table on real data and says for every record which bytes it writes where, in order-free form (what must be stored when its ADD arrives). Memory = bytes by the address rule of 6.1. Matrix and attention records with the exact integers of the attention tile, `eng_layer` with those of the expert engine, vector records with the first version of the vector tile (norm and rotation, router choice, residual, new keys and values).
   Written from sections 7 and 8, never from RTL. It must also give the traffic of every node (which packets, how many bytes), because the benches of the memory node, the tile control and the engine adapter will take their stimuli from it: one function per node kind that returns records in, requests out, answers in, writes out.
3. **`check_table.py`**: plays the table without data and refuses it for every fault that section 14 lists (read before its ADD, written twice, regions that overlap while both live, a counter with another sum than somebody waits for or shared against the rule, overflow of a store or FIFO, a group read with the wrong number of members, an address outside its region, a shape that the circuits cannot do, ...).
4. Two small model files A and B as section 18 asks, three layers, two steps, one and two waves; then the tables of MiniMax M4 and DeepSeek V4.1-Flash at product size without data (records per layer: 26 in one wave and 116 in four are the old numbers; time of the table record by record within 5 % of `play.py`).

Say plainly where section 7 or 8 cannot be done as written; propose the smallest change and tell the coordinator through the mail file.
First milestone, within about an hour: model A, one layer, one wave, DEMO size: table, image, reference. End by 15:30 UTC with what stands then.

Notes from the coordinator:
- soc.md section 21 and the pages of the first round changed some fields after section 8 was written; `studies/soc_arch/records.py` is the newest source of fields, and the copies in `$S/dbg/soc/{ctl,mesh,dma}` may be newer than main's (compare, say which one you took).
- `sw/ctl/ctl.h` and `docs/design/ctl.md` in `$S/dbg/soc/ctl` still change until 14:00 UTC. Keep everything that depends on the form of the head in one function.
- Real weights are not needed and cannot be loaded; random numbers in the circuits' own formats. For product size: sizes and addresses only.
- The window at the end of a step is too short today to rewrite worn blocks (`$S/dbg/soc/mail/ctl.md`, 11:44 UTC, point 1); the head of the table has or gets a field `pause`. Leave a place for it, do not solve it.

**Machine (12:10 UTC):** it is full (load 40 on 4 processors, 6 GB of memory free). At most one Python process of yours at a time, below 1 GB, `nice -n 5`; no pools of workers; big tables with numpy, not with loops in Python. Work copy: sparse, at a42b5fb (`docs/{design,handover,notes} model results rtl rules studies tb tools`).
Python: `$S/eda/bin/python3` (3.13 with numpy). `S=$S`.
