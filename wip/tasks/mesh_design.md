# Task: designer of the mesh and of the source-synchronous links
Work copy `$S/dbg/soc/mesh`, work folder `$S/dbg/soc/work_mesh`, mail file `$S/dbg/soc/mail/mesh.md`. A checker works beside you from the first minute (`tb/soc/mesh/`).

Read first: soc.md sections 4, 5 (all of it), 15, 16, 17 (rows 2 and 3, port list), 18 (small mesh); `docs/notes/notes_soc_noc.md`; `docs/design/common.md`; drafts in `$S/work_soc_noc/syn/rtl/`; `studies/soc_arch/route.py` (the rule of the router).

Build in `rtl/soc/`:
1. `mesh_pkg.sv`: header fields of both planes. Data width of each plane, queue depths and size of the mesh are parameters: the bus-width study wants 512, 1,024, 2,048 and 4,096 bits without a change of code.
2. `ss_port`: link between two touching tiles, both ways. The sender sends its inverted clock with the data; the receiver writes with this clock into a queue of 10 words; only valid and credit pass the ring of 6 entries; reading starts once and nothing is synchronised again. The start value can be read and forced. At 1 GHz the phase
   between both clocks may move by 1,760 ps while words flow. Credits start only after the receiver's own reset, so tiles may leave reset in any order.
3. `gray_port` for long links (register every 0.8 mm, clock sent along, 16 words, Gray pointers through 3 registers) and the packer for 7 words in 8 beats (both directions).
4. `mesh_router` (both planes, copies by mask, round robin per output, counters of words and blocked cycles) and `mesh_node` (two routers, eight ports, socket to the unit, x and y from the neighbours).
5. Assertions inside for what the rest relies on (no overflow, one copy per target, a word is never sent without a credit).

Then measure: synthesis of ports and routers at full width (plan: 0.177 and 0.044 mm2 with links, 1 GHz typical, aim 1.15); timing of a real link: two neighbouring ports with two clocks, every data wire checked for set-up and hold against the clock that travels with it, at the typical and the slow corner, with the recipe of `notes_soc_noc.md` section 6. Do it on a
narrow version (64 to 128 bits) after placement and routing if the machine allows, and say plainly what the narrow version does not show.
First milestone (write it into the mail file, within about an hour): headers, `ss_port` and the router pass lint. End by 14:00 UTC with what stands then.
