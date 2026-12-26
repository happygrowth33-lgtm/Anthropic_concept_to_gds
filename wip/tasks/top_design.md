# Task: designer of the small compute die (demonstrator, step 12 of soc.md)
Work copy `$S/dbg/soc/top`, work folder `$S/dbg/soc/work_top`, mail file `$S/dbg/soc/mail/top.md`. A checker works beside you from the first minute (`tb/soc/die/`).
Read first: soc.md 4, 5, 6, 8, 13, 15, 17 (port lists), **18 (what has to be shown)**; the mail files of the pairs `mem`, `tile`, `eng`, `vec` and `round2.md` (their port lists are the newest truth); `rtl/soc/` of the first round; `sw/ctl/`; `tools/soc/mkchip.py` and `soc_ref.py`; `$S/dbg/soc/integrate_todo.md`.
**Aim:** for the first time one compute die runs: a program on the RISC-V core reads a step table and plays layers of two small models through the real circuits, over the mesh, every node on a clock of its own phase. Weights come from flash (model), keys, values and the ring lie in HBM (model behind the real controller).
Build:
1. `rtl/soc/soc_small.sv`: mesh x 0 to 2, y 0 to 3 as in section 18: y 0 two ports (`mem_node`, `mem_end`, `hbm_ctrl`), y 1 and 2 four attention tiles (`tile_ctl`, `attn_tile` ROWS 8, `tile_out`), y 3 two vector tiles, (0,1) `eng_adapter` with `expert_engine` NCH 2, ROWS 4 and its flash channels, (0,3) `ctl_core`. One clock input per node, 500 MHz for the core from its node.
   Sizes are parameters or a package, never typed twice; every place where the small die differs from the real one (8 x 13 nodes, second plane, bridge) stands in a list in the page.
2. What no pair owns and the die needs: node registers and their addresses (section 13, 0x4000_0000), reset tree and start (service chain in its simplest form), the way of interrupts, `links_up`, counters of speed. Keep it small.
3. **Start with stand-ins:** a block that is not there yet is a small behavioural module with the same ports in `tb/soc/die/stand/` (you write the first ones, the checker owns them afterwards). Order: mesh + core + one port first (the program writes to HBM and reads it back over the mesh), then the vector tiles, attention tiles, engine.
4. File lists for lint, simulation and synthesis (`tb/soc/die/files.py`), so that a newer version of a block is taken by one line.
5. The program: the same binary for both models. What the die needs and `sw/ctl` lacks goes to its owner's folder as a patch in `work_top/patches/`.
**Report every joint that does not fit** in `mail/round2.md` at once, with both files and lines: this is the first time that anybody puts these blocks side by side, and finding such places early is half of this task.
Not yours: bridge and host link, the size of the product, layouts.
Page: `docs/design/soc_small.md`: picture as text, what is real, what is a stand-in, what differs from the product, how to run it.
Milestones: top with stand-ins lint clean 18:15 UTC; core + mesh + port run 19:00; first complete layer 21:00; report 22:00.
