# Task: checker of the bridge and of the host link (step 10 of soc.md)
Work copy `$S/dbg/soc/brg` (you own `tb/soc/brg/`), work folder `$S/dbg/soc/work_brg`, mail file `$S/dbg/soc/mail/brg.md`. Read the designer's sheet `tasks/brg_design.md`, too.
Reference from soc.md 5 and 12, never from the RTL. Bench: two bridges back to back through real `ucie_adapter` ends and the model of the PHY (`tb/ucie/`, `tb/two_die/`), each die with its own clock, flit errors at rates 0, 1e-3 and 1e-2 (both halves of a flit: `$S/dbg/chip/two_work/prop/phy_model_damage.patch`), a small mesh (2 x 3, rows 5 to 7) on each side.
Show or refute:
1. random packets of all kinds both ways: each arrives once, unchanged, in the order the plan promises, with `far` cleared, at the right row, HWR with a place that is free; places come back once each;
2. both directions full, one receiver that stops for a long time: the other direction goes on, nothing hangs;
3. words offered before the link is up, link lost in the middle, reset of one side: nothing disappears without a report;
4. rates (goal: 236 and 188 GB/s each way at once) with and without errors, delay from mesh to mesh, most words under way;
5. host link: AXI4 with random stalls, bursts that cross 4 KiB, reads beside writes, registers, wrong addresses answered with an error;
6. `SOC_CDC_RANDOM` on, and one planted fault that only late bits find; at least 12 planted faults in all, every one found.
