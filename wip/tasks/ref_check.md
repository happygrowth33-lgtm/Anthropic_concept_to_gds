# Task: checker of the step tables and of the reference
Work copy `$S/dbg/soc/ref` (you own `tb/soc/ref/`), work folder `$S/dbg/soc/work_ref`, mail file `$S/dbg/soc/mail/ref.md`. The designer works at the same time in `tools/soc/`. Python only; keep every run under about a minute.

Everything that is built later is compared with this reference: an error in it becomes an error of the chip that nobody sees. So:
1. Write `tb/soc/ref/plain.py`: the same small models A and B as **plain matrix products on whole arrays** (one layer: operands, W_Q and W_KV, rotation, attention over the listed blocks, W_O, router, 4-bit activations, chosen experts with SwiGLU, sums, residual), straight from the equations, without tables, tiles, shares, ports, waves or records.
   Use the exact number formats and rounding places of the circuits (their references: `tb/attn/ref.py`, `tb/engine/ref_engine.py`, `tb/m4.py`, `tb/vec/`). The result of a whole layer and of two steps must equal what `soc_ref.py` leaves in memory, bit by bit, for at least 20 seeds, both models, one and two waves.
2. Read soc.md sections 7 and 8 yourself and write the share formulas once more (`shares.py`); compare with the designer's for all shapes that A, B, M4 and V4.1-Flash use at product size: every output of every token and head exactly once, one writer per 256-byte word.
3. **Plant at least 15 faults in tables** (a missing wait, a counter used twice, two regions on one place, a wrong number of members, a step that is 64 bytes too short, a patch with the wrong factor, wrong mask, ...) and see that `check_table.py` refuses each one; plant at least 10 in `soc_ref.py` and see that your comparison finds each one. A missed one is reported with the smallest example.
4. Run the images of all tables through the program of the controller on the virtual controller (`tb/soc/ctl/fw_virt.py` in `$S/dbg/soc/ctl`, read it, copy what you need, do not write there): every record leaves with the right words, targets and order, for three steps in a row.
5. Is the traffic per node that `soc_ref.py` gives complete? Add it up: bytes read and written per port and tile against the sizes of the matrices.
First milestone, within about an hour: `plain.py` for model A, one layer. End by 15:30 UTC with what stands then.

**Machine (12:10 UTC):** it is full (load 40 on 4 processors, 6 GB of memory free). At most one Python process of yours at a time, below 1 GB, `nice -n 5`; no pools of workers; big tables with numpy, not with loops in Python. Work copy: sparse, at a42b5fb (`docs/{design,handover,notes} model results rtl rules studies tb tools`).
Python: `$S/eda/bin/python3` (3.13 with numpy). `S=$S`.
