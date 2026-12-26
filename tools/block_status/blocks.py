"""State of every block, from the package down to the hard macros. One line per block:
(level, name, module, RTL, tests, planted faults, layout, what is open). A state is (kind, words); kinds: ok done, go under way, no not started, bad failed,
off outside this design (a model on purpose, put aside, or nothing to do). build.py makes the page and the tree in text from it."""
TIME = "26 December 2026, 09:05 UTC"
ok, go, no, bad, off = (lambda k: lambda t="": (k, t))("ok"), (lambda k: lambda t="": (k, t))("go"), (lambda k: lambda t="": (k, t))("no"), (lambda k: lambda t="": (k, t))("bad"), (lambda k: lambda t="": (k, t))("off")
N = None                                                        # a level that only groups others
B = [
 (0, "Package, 2.5D", "", N, N, N, go("floor plan"), "4,956 mm² of interposer, 5.8 reticles. 5.5 are made today, larger ones are announced for 2027. For hours, heat allows about 0.6 of the 3.07 TB/s per stack"),

 (1, "HBF stack ×4", "", N, N, N, N, ""),
 (2, "NAND core dies", "nand_model", off("model"), ok("6 of 6"), N, off("none"), "A model on purpose: cell timing, wrong cells, failures"),
 (2, "Base die", "hbf_base_die", ok("repaired"), go("16 channels pass"), go("90 to run"), go("frame drawn"), "All 16 channels together read 3,509 GB/s through the real link on today's circuits; 3,072 are wanted. The flash behind them is a stand-in in this run. A run with everything real has not been built yet"),
 (3, "Always-on part, resets, power-up", "hbf_aon hbf_rst hbf_sbreg", ok("repaired"), ok("14 of 14"), ok("21 of 21"), ok("all accepted"), "The always-on part reaches 1.15 GHz where 200 MHz are needed, the sideband registers 1.63 GHz. The planted faults are missing clock crossings"),
 (3, "One channel ×16", "hbf_base_die_ch", ok("frozen"), ok("35 of 35"), go("2 of 62 so far"), go("clock tree"), "One seed at the small size, also with failing blocks, power cuts and flash dies that do not answer. 795 MHz in the estimate with the real pins of all nine blocks, 538 under slow conditions: two connections between blocks need a register stage each"),
 (4, "UCIe adapter", "ucie_adapter", ok("final"), ok("45 of 45"), ok("91 of 91"), go("clock tree"), "Formal proof at full size: no flit lost, doubled or out of order. 1.06 GHz in the estimate, 44 slow edges to repair"),
 (4, "AXI over UCIe", "hbf_link_dev", ok("repaired"), ok("36 of 36"), ok("50 of 50"), go("in routing"), "About one start in 120 stayed dead for ever. Repaired at both ends; 1,280 starts since then, none dead. 1.05 GHz in the estimate"),
 (4, "Command routing", "hbf_route", ok("frozen"), ok("18 of 18"), ok("with registers"), go("clock tree"), "1.13 GHz in the estimate, no violation at this stage. Its formal proof has to be adapted to the rebuilt files"),
 (4, "Read path", "hbf_rd_core", ok("frozen"), ok("30 of 30"), go("19 of 60, earlier version"), go("clock tree"), "Level above the parts: 12 blocks, 44 memories, 157,703 cells. 1.02 GHz in the estimate, 444 MHz before its clock tree was planned. Whether it can be routed as it is, is open"),
 (5, "Read port ×4", "hbf_rd_port", ok("frozen"), N, N, ok("1.10 GHz"), "Accepted: every check passed, the layout is proven equal to the RTL for all inputs"),
 (5, "Page lookup ×4", "hbf_rd_dir", ok("frozen"), N, N, ok("1.20 GHz"), "Accepted"),
 (5, "Crossbar, sense, fill", "hbf_rd_xbar _sense _fill", ok("frozen"), N, N, go("with read path"), ""),
 (5, "ECC decoder ×5", "hbf_ecc_dec", ok("frozen"), ok("18 of 18"), go("41 of 42, earlier version"), ok("1.04 GHz"), "Accepted. The missed planted fault changes only power. The netlist of the synthesis decoded 219,507 words beside the RTL without a wrong answer, the finished one 109,998 without a difference; the formal comparison stays undecided for 426 of 26,709 functions"),
 (4, "Write path", "hbf_wr_core", ok("frozen"), ok("46 of 46"), go("55 of 55, earlier version"), go("two of three"), "Takes 3.48 GB/s of writes per channel; the program time of the flash allows 3.50"),
 (5, "Control", "hbf_wr_ctl", ok("frozen"), N, N, ok("1.16 GHz"), "Accepted, with 13 memories. The hold miss of the version before is repaired"),
 (5, "Waiting pages", "hbf_wr_dir", ok("frozen"), N, N, ok("1.26 GHz"), "Accepted"),
 (5, "Data, encoder, command arbiter", "hbf_dat", ok("frozen"), ok("8 of 8"), N, go("one of two"), "The only part that talks to the flash dies, hbf_cmd, is accepted with 1.83 GHz. Data and encoder: 98,004 cells, 1.08 GHz in the estimate, 415 slow edges to repair. The tests are those of the arbiter"),
 (4, "Block management", "hbf_blk", ok("frozen"), ok("28 of 28"), go("73 of 73, earlier version"), ok("1.09 GHz"), "Accepted: 30,293 cells and 15 memories"),
 (4, "Registers and error log", "hbf_csr hbf_log", ok("frozen"), ok("63 of 63"), go("117 of 117, earlier version"), ok("1.20 GHz"), "Accepted, one layout together with heat control (hbf_mgt): 795 MHz under slow conditions. Routed by another agent; 54 straps of its supply grid ended too early and have been made longer"),
 (4, "Heat control", "hbf_therm", ok("frozen"), ok("10 of 10"), ok("37 of 37"), ok("with registers"), "With a model of the stack it settles at 84.5 °C"),
 (4, "Start-up and saved tables", "hbf_boot", ok("frozen"), go("22 to repeat"), go("64 to run"), ok("1.01 GHz"), "First start, service, warm start and power cuts pass on the frozen files. One known way to wrong data is left; it needs three faults at once and is planned for round two. Layout accepted, routed by another agent: 669 MHz under slow conditions"),
 (4, "Pins to the core dies", "hbf_pins", ok("frozen"), N, N, go("routed"), "Tested inside the channel. Routed by another agent without a routing violation. 1,003 MHz from pin to pin, 870 under slow conditions, both comparisons with the RTL clean. Not accepted: its supply voltage drops by 72 mV at the upper edge, 35 are allowed. A copy with more supply straps there is being checked"),
 (3, "Wires to the PHY ×8", "hbf_die_band", ok("written"), N, N, go("to repeat"), "Repeaters only. One of the two kinds was routed without a violation, but laid out without the load of its neighbours: 3,191 of its 9,093 output pins are too slow with it. A strong cell beside every pin cures that in a trial on the other kind"),
 (3, "UCIe PHY ×16", "", off("put aside"), N, N, off("put aside"), "Put aside for now; a model takes its place"),
 (3, "Test port, self test, spare connections", "", no("round two"), N, N, N, "Not started"),

 (1, "NPU compute die ×2", "", N, N, N, go("floor plan"), "64 attention tiles have a place on each die; all performance figures use this number"),
 (2, "Flash end", "npu_flash_end", ok("written"), ok("6 of 6"), no("open"), go("clock tree"), "UCIe adapter, link, registers and four page readers, 0.65 × 1.35 mm. 1.23 GHz in the estimate"),
 (3, "Page reader ×4", "npu_rd_lane", ok("repaired"), ok("12 of 12"), go("8 of 8, not stored"), go("clock tree"), "Clock tree by another agent, after a repair. 0.92 GHz in the estimate, so 8 % below the aim; 186 slow edges. Known fault: if the link is lost while pages are being read, the readers do not come back without a reset"),
 (3, "AXI over UCIe, NPU side", "npu_link_host", ok("repaired"), ok("36 of 36"), N, go("clock tree"), "219.4 GB/s of read data per link. 1.05 GHz in the estimate, 282 slow edges"),
 (2, "Staging ring in HBM", "weight_stage", ok("repaired"), ok("20 of 20"), go("23 of 23, not stored"), go("clock tree"), "1.09 GHz in the estimate, 25 slow edges. Its formal proof has to be adapted to the rebuilt files"),
 (2, "Expert engine", "expert_engine", ok("written"), ok("10 of 10"), no("24 prepared"), go("clock tree"), "191.5 GB/s of weights per channel. The slowest part is npu_mid_core with 949 MHz in the estimate. npu_hbm_end and npu_edge_a have their clock tree now, repaired by another agent"),
 (3, "Dispatcher, token lists, sums", "npu_disp eng_reduce", ok("written"), ok("pass"), no("with engine"), ok("1.14 GHz"), "Both layouts accepted, routed by another agent: the sums reach 1.25 GHz, 830 MHz under slow conditions, the dispatcher with its lists 1.14 GHz and 779 MHz. Two of its supply straps ended too early and have been made longer"),
 (3, "Routing, top-k, norm", "router_top4 block_topk norm_rope_unit", ok("written"), ok("95 of 95"), go("46 of 46, earlier version"), go("two of three"), "The router and the choice of the best blocks are accepted, both routed by another agent: 1.12 and 1.19 GHz, 746 and 783 MHz under slow conditions. Norm and position code have their clock tree, 0.99 GHz in the estimate; the router with its token lists and five memories 1.07 GHz, as reported by another agent. Counts include SwiGLU"),
 (3, "SwiGLU lanes", "swiglu_lane", ok("written"), ok("with routing"), go("with routing"), ok("1.12 GHz"), "Accepted, the first compute block of the NPU; 748 MHz under slow conditions"),
 (3, "FP4 tile, 16,384 MACs", "mac_tile_fp4", ok("written"), ok("8 of 8"), go("5 of 5, not stored"), go("clock tree"), "0.4 × 3.0 mm, clock tree by another agent. 1.11 GHz in the estimate, 97 % full, and 1,511 paths are up to 360 ps too slow at its pins. Waits for its group and row"),
 (4, "Group of 32 rows ×4", "pe_group_fp4", ok("written"), N, N, go("to repeat"), "The first version was routed; in the fast corner some weights arrive 13 ps too early. A new clock tree cures it in a trial"),
 (5, "Row of 128 MACs ×32", "pe_row_fp4", ok("written"), N, N, go("clock tree"), "The first version was routed: 1,232 MHz, 812 under slow conditions, also in 2 nm. New version with a clean power grid: 1.23 GHz in the estimate, 116 slow edges"),
 (2, "Attention unit, FP8", "attn_tile", ok("written"), ok("18 of 18"), go("36 of 36, earlier version"), go("wires drawn"), "Equal to the exact reference bit by bit, with 8, 16, 32 and 128 rows. Two result ports are too few for matrices of fewer than 4,864 inputs: V4.1-Flash falls from 98.1 to 86.7 tokens per second and user, M4 loses nothing. Eight ports repair it. Another agent has drawn the wires between its 34 blocks: every signal is connected, both supplies still lie in four pieces, and its clock has not been checked"),
 (3, "FP8 row", "fp8_row_core", ok("written"), N, N, ok("1.09 GHz"), "Accepted, the first block of the attention unit; 720 MHz under slow conditions. A tile holds many of these rows side by side"),
 (3, "Groups of rows, head, wires", "attn_group attn_head attn_turn", ok("written"), N, N, go("clock tree"), "1.01 and 1.04 GHz in the estimate"),
 (2, "HBM4 controller", "hbm_ctrl", ok("repaired"), go("20 of 20 small"), no("open"), go("clock tree"), "192 GB/s per channel together with attention traffic. All tests pass with one of the eight pseudo-channels, and 263,307 random commands keep every HBM4 rule; the full width is still to be repeated. Layout by another agent, as reported: 131,958 cells, 96 memories, 1.06 GHz in the estimate"),
 (2, "Control processors", "", no("plan"), N, N, N, "Plan repaired and calculated for 35 open models: one small RISC-V controller (Ibex) per die"),
 (2, "On-die network and clocks", "", no("plan"), N, N, N, "A mesh with two planes, in the same plan; 56 mm² of circuits per die. Nothing is built yet"),

 (1, "HBM4 stack ×8", "hbm model", off("model"), ok("pass"), N, off("none"), "A model on purpose, checked command by command against the HBM4 rules"),
]
# short names of the blocks of a channel for the table of clock, area and power
NAMES = {"ucie_adapter_wrap": "UCIe adapter", "hbf_link_dev": "AXI over UCIe", "hbf_route": "Command routing", "hbf_rd_dir": "Page lookup", "hbf_rd_port": "Read port", "hbf_ecc_dec": "ECC decoder",
 "hbf_rd_core": "Page buffers, crossbar", "hbf_wr_ctl": "Write control", "hbf_dat": "Write data, encoder, arbiter", "hbf_blk": "Block management", "hbf_mgt": "Registers, log, heat control",
 "hbf_boot": "Start-up, saved tables", "hbf_base_die_ch": "Between the blocks: wiring, sideband", "hbf_die_band": "Wiring to the PHY", "hbf_die_pins": "Pins to the core dies"}
