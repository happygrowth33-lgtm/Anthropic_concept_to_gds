# Task: checker of the mesh and of the source-synchronous links
Work copy `$S/dbg/soc/mesh` (you own `tb/soc/mesh/`), work folder `$S/dbg/soc/work_mesh`, mail file `$S/dbg/soc/mail/mesh.md`. The designer works at the same time in `rtl/soc/`.

Read the same sections of soc.md as the designer (4, 5, 15, 17 rows 2 and 3 with the port list, 18). Write your own routing function from the text of 5.4 and compare it with `studies/soc_arch/route.py` before you trust either.

The bench has to show, or to refute:
1. **Links alone:** two clocks of the same frequency, any start phase, a phase that moves at random and slowly while words flow, jitter, resets released in any order and at any time. No word lost, doubled or changed. It must **fail** when the phase moves more than allowed: find the value where it begins to fail and compare it with 1,760 ps.
2. **Router alone** against the reference: all kinds of packets, masks with copies, the bridge rows, back-pressure on every output.
3. **Mesh 3 x 3 and 3 x 4, every tile on its own clock phase:** random traffic of all kinds in both planes, altogether at least 1,000,000 cycles, at least 5 seeds: every target gets exactly one copy, nobody else gets one, the order between the same sender and target holds, the mesh never stops (watch for circles of waiting links).
4. **Rates, measured:** words per cycle on one link (1.0), cycles per hop (6), rate of the loaded mesh against the same mesh on one clock (plan 97 %), GB/s that a memory port gets out to 16 tiles (needed 200), the same with data widths of 512, 1,024 and 2,048 bits. Write these to `$S/dbg/soc/work_mesh/rates.json`; the bus-width study reads them.
5. At least 10 planted faults (ring one entry shorter, credit given too early, mask not cut in a copy, clock not inverted, Gray pointer without its register, ...), every one caught.
Prove small invariants with the formal tools if it is cheap (`$S/formal/tools`, `formal/`): no overflow of the queues, credits never below zero.
First milestone (within about an hour): the bench runs against the first `ss_port`. End by 14:00 UTC.
