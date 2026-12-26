# Task: checker of the small compute die (demonstrator, step 12 of soc.md)
Work copy `$S/dbg/soc/top` (you own `tb/soc/die/`), work folder `$S/dbg/soc/work_top`, mail file `$S/dbg/soc/mail/top.md`. Read the designer's sheet `tasks/top_design.md`, too.
The reference is `tools/soc/soc_ref.py` with `mkchip.py` (numpy, written from sections 7 and 8 of soc.md, not from RTL): it gives the tables, the contents of HBM and flash before the first step and every word that has to be written, by whom and where. Test the reference first: a planted mistake in a table or in the memory has to show.
Bench `tb/soc/die/`:
1. clocks: same period for all nodes, own random phase that moves slowly by up to 1,760 ps, other seeds each time; `SOC_CDC_RANDOM` on; flash and HBM as models with random delays; a bench that can start with stand-ins for blocks that are still missing;
2. watchers on the mesh: every packet is taken once by the right node, no place is given back twice, nothing comes out that nobody asked for; time stamps, so that a stop is found within 20 us with the name of the record that waits and for what;
3. every word written to HBM and every token compared with the reference, in the place and with the value; words that were never written count as errors;
4. two models: A like M4, B like V4.1-Flash (section 18), one and two waves, three layers, two steps, **with the same program file** (compare its hash);
5. points (1), (2), (4), (5), (6) of "Passed if" in section 18; for (2) as many seeds as the time allows, at least 3 for each model; say how many;
6. at least 12 planted faults over all blocks and joints (a counter that is told too early, a mask of the wrong tile, a word of the neighbour, a place not given back, a record played twice, a wait left out ...), every one found.
7. measured beside it, without a promise: time per layer against the time that the package simulation gives for the same small sizes, cycles per record of the core, use of the mesh links, of the HBM ports and of the flash; where the time goes.
Say clearly what a small die does not show (speed of the product, 104 tiles, two dies, UCIe, real flash circuits).
