"""State of every block, from the package down to the hard macros. One line per block:
(level, name, module, RTL, tests, planted faults, layout, what is open). A state is (kind, words); kinds: ok done, go under way, no not started, bad failed,
off outside this design (a model on purpose, put aside, or nothing to do). build.py makes the page and the tree in text from it."""
TIME = "25 December 2026, 23:35 UTC"
ok, go, no, bad, off = (lambda k: lambda t="": (k, t))("ok"), (lambda k: lambda t="": (k, t))("go"), (lambda k: lambda t="": (k, t))("no"), (lambda k: lambda t="": (k, t))("bad"), (lambda k: lambda t="": (k, t))("off")
N = None                                                        # a level that only groups others
B = [
 (0, "Package, 2.5D", "", N, N, N, go("floor plan"), "4,956 mm² of interposer, 5.8 reticles. 5.5 are made today, larger ones are announced for 2027. For hours, heat allows about 0.6 of the 3.07 TB/s per stack"),

 (1, "HBF stack ×4", "", N, N, N, N, ""),
 (2, "NAND core dies", "nand_model", off("model"), ok("6 of 6"), N, off("none"), "A model on purpose: cell timing, wrong cells, failures"),
 (2, "Base die", "hbf_base_die", go("one repair"), go("one open"), no("prepared"), go("frame ready"), "All 16 channels at the same time read 3,509 GB/s through the real link, more than the 3,072 wanted; the flash behind it is a stand-in. The same run showed a real fault: after about one start in 120, a link stays dead because both ends wait for each other. The cause is found, the repair is in test. 28 other tests pass"),
 (3, "Always-on part, resets, power-up", "hbf_aon hbf_rst hbf_sbreg", ok("repaired"), ok("13 of 13"), ok("17 of 17"), go("to repeat"), "Laid out without routing violations; repeated because its ports changed. The planted faults are missing clock crossings"),
 (3, "One channel ×16", "hbf_base_die_ch", ok("written"), ok("33 of 33"), go("62 prepared"), go("clock tree"), "On the frozen circuits, also with failing blocks, power cuts and flash dies that do not answer. The wiring between the blocks reaches 859 MHz in the estimate and now sets the clock of the whole channel"),
 (4, "UCIe adapter", "ucie_adapter", ok("final"), ok("45 of 45"), ok("91 of 91"), go("queued"), "Formal proof at full size: no flit lost, doubled or out of order. 1.06 GHz in the estimate"),
 (4, "AXI over UCIe", "hbf_link_dev", go("one repair"), go("to repeat"), go("to repeat"), go("clock tree"), "The start fault is here: an empty message counted as waiting data. Its layout was stopped for the repair. 18,300 flip-flops and 57 memories, 1.04 GHz in the estimate"),
 (4, "Command routing", "hbf_route", ok("repaired"), ok("18 of 18"), ok("with registers"), go("queued"), "Waiting registers proven never to lose a command. 1.13 GHz in the estimate"),
 (4, "Read path", "hbf_rd_core", ok("repaired"), ok("28 of 28"), go("19 of 19 so far"), go("clock tree"), "Level above the parts: 12 blocks and 44 memories. Was the slowest block of the die with 444 MHz; a planned clock tree brings it to 886 MHz in the estimate"),
 (5, "Read port ×4", "hbf_rd_port", ok("repaired"), N, N, ok("1.10 GHz"), "Accepted: every check passed, the layout is proven equal to the RTL for all inputs"),
 (5, "Page lookup ×4", "hbf_rd_dir", ok("repaired"), N, N, ok("1.20 GHz"), "Accepted"),
 (5, "Crossbar, sense, fill", "hbf_rd_xbar _sense _fill", ok("written"), N, N, go("with read path"), ""),
 (5, "ECC decoder ×5", "bch_dec", ok("rebuilt"), ok("18 of 18"), ok("35 of 36"), go("1.04 GHz"), "In the fast corner some signals arrive 7 ps too early. The next version is routed without a violation, its checks are running. The missed fault changes only power"),
 (4, "Write path", "hbf_wr_core", ok("repaired"), ok("46 of 46"), ok("55 of 55"), go("two parts"), "Takes 3.48 GB/s of writes per channel; the program time of the flash allows 3.50"),
 (5, "Control", "hbf_wr_ctl", ok("repaired"), N, N, go("1.16 GHz"), "With 13 memories. Proven equal to the RTL, but in the fast corner some signals arrive 11 ps too early; third version is running"),
 (5, "Open-page table", "hbf_wr_dir", ok("repaired"), N, N, ok("1.26 GHz"), "Accepted"),
 (5, "Data, encoder, command arbiter", "hbf_dat", ok("written"), N, N, go("clock tree"), "32 memories, the three encoders and the arbiter in one block. 1.07 GHz in the estimate"),
 (4, "Block management", "hbf_blk", ok("repaired"), ok("75 of 75"), ok("73 of 73"), ok("1.09 GHz"), "Accepted: 30,293 cells and 15 memories. In random tests, one rare case could erase a wrong block; repaired"),
 (4, "Registers and error log", "hbf_csr hbf_log", ok("repaired"), ok("62 of 62"), ok("117 of 117"), go("queued"), "One block of the layout together with heat control, 1.19 GHz in the estimate"),
 (4, "Heat control", "hbf_therm", ok("repaired"), ok("6 of 6"), N, go("with registers"), "With a model of the stack it settles at 84.5 °C. The old start values would have let the flash get to 88 °C"),
 (4, "Start-up and saved tables", "hbf_boot", ok("repaired"), go("last repeats"), go("to repeat"), go("clock tree"), "Two faults with flash dies that do not answer are repaired. One known way to wrong data is left; it needs three faults at once and is planned for round two. 0.99 GHz in the estimate"),
 (4, "Pins to the core dies", "hbf_pins", ok("written"), N, N, go("routing"), "Tested inside the channel, 955 MHz in the estimate"),
 (3, "UCIe PHY ×16", "", off("put aside"), N, N, off("put aside"), "Your decision; a model takes its place"),
 (3, "Test port, self test, spare connections", "", no("round two"), N, N, N, "Starts when all circuits are merged and tested"),

 (1, "NPU compute die ×2", "", N, N, N, go("floor plan"), "64 attention tiles have a place on each die; all performance figures use this number now"),
 (2, "Flash end", "npu_flash_end", ok("written"), ok("54 of 54"), no("open"), go("queued"), "UCIe adapter, AXI over UCIe and four page readers in one block, 0.65 × 1.35 mm. Reads 191.5 GB/s per channel"),
 (3, "Page reader ×4", "hbf_rd_lane", ok("repaired"), ok("12 of 12"), ok("8 of 8"), go("queued"), "Three findings of the outside review repaired"),
 (2, "Staging ring in HBM", "weight_stage", ok("repaired"), ok("20 of 20"), ok("23 of 23"), go("placed"), "128 instead of 64 slots: with 64, a real layer of V4.1-Flash ran at 176 instead of 192 GB/s. 1.09 GHz in the estimate"),
 (2, "Expert engine", "expert_engine", ok("written"), go("6 pass so far"), no("24 prepared"), go("first part"), "The part that shifts activations into the tiles is placed: 1.17 GHz in the estimate. Whole-engine tests on the merged circuits follow"),
 (3, "Dispatcher, token lists, sums", "", ok("written"), ok("pass"), no("with engine"), no("open"), "800 random runs of the dispatcher"),
 (3, "Routing, top-k, norm", "router_top4 block_topk norm_rope_q8", ok("written"), ok("95 of 95"), ok("46 of 46"), go("queued"), "Counts include SwiGLU"),
 (3, "SwiGLU lanes", "swiglu_q4", ok("written"), ok("with routing"), ok("with routing"), go("placed"), "1.12 GHz in the estimate"),
 (3, "FP4 tile, 16,384 MACs", "mac_tile_fp4", ok("written"), ok("pass"), ok("5 of 5"), go("after the group"), "0.4 × 3.0 mm. A new clock trunk reaches all four groups within 3 ps"),
 (4, "Group of 32 rows ×4", "pe_group_fp4", ok("written"), N, N, go("to repeat"), "1.34 GHz without routing violations, but in the fast corner some weights arrive 13 ps too early. A new clock tree cures it in a trial; the layout waits for the new row"),
 (5, "Row of 128 MACs ×32", "pe_row_fp4", ok("written"), N, N, go("1.23 GHz"), "812 MHz in the slow corner; also in 2 nm. New version with the clean power grid waits for its routing, 1.24 GHz in the estimate"),
 (2, "Attention unit, FP8", "attn_tile", ok("written"), ok("18 of 18"), ok("36 of 36"), go("queued"), "Results equal the exact reference bit by bit; cut into groups of 8 rows for the layout"),
 (3, "FP8 row", "fp8_row", ok("written"), N, N, go("1.13 GHz"), "739 MHz in the slow corner. No routing violations; new version with the clean power grid queued"),
 (3, "Exponent, divider, buffers", "attn_exp _norm _kvbuf …", ok("written"), N, N, go("queued"), ""),
 (2, "HBM4 controller", "hbm_ctrl", ok("repaired"), go("20 of 20 small"), no("open"), no("open"), "192 GB/s per channel together with attention traffic. After two repairs all tests pass with one of the eight pseudo-channels, and 263,307 random commands keep every HBM4 rule; the full width is still to be repeated"),
 (2, "Control processors", "", no("plan"), N, N, N, "Plan repaired and calculated for 35 open models: one small RISC-V controller (Ibex) per die"),
 (2, "On-die network and clocks", "", no("plan"), N, N, N, "A mesh with two planes, in the same plan; 56 mm² of circuits per die. Nothing is built yet"),

 (1, "HBM4 stack ×8", "hbm model", off("model"), ok("pass"), N, off("none"), "Only a model, as you asked; checked command by command against the HBM4 rules"),
]
# finished layouts for the second figure: (block, words, facts)
DONE = [
 ("hbf_blk", "Block management, accepted", "30,293 cells, 15 memories, 1,094 / 738 MHz"),
 ("hbf_rd_port", "Read port, accepted", "42,707 cells, 1,103 / 734 MHz"),
 ("hbf_wr_dir", "Open-page table, accepted", "41,558 cells, 1,261 / 841 MHz"),
 ("hbf_rd_dir", "Page lookup, accepted", "28,098 cells, 1,203 / 793 MHz"),
 ("hbf_ecc_dec", "ECC decoder", "84,863 cells, 1,036 / 690 MHz"),
 ("hbf_wr_ctl", "Write path, control", "22,913 cells, 13 memories, 1,162 / 791 MHz"),
 ("hbf_wr_pln", "Plane scheduler, now part of the control", "26,463 cells, 1,092 / 736 MHz"),
 ("hbf_die_aon", "Always-on part", "15,152 cells, own clock of 200 MHz"),
 ("pe_group_fp4", "NPU: 32 rows of the FP4 tile", "32 rows of 128 multipliers; to be repeated for hold time"),
 ("pe_row_fp4", "NPU: FP4 row", "38,176 cells, 1,232 / 812 MHz"),
 ("fp8_row", "NPU: FP8 row", "31,177 cells, 1,128 / 739 MHz"),
]
# short names of the blocks of a channel for the table of clock, area and power
NAMES = {"ucie_adapter_wrap": "UCIe adapter", "hbf_link_dev": "AXI over UCIe", "hbf_route": "Command routing", "hbf_rd_dir": "Page lookup", "hbf_rd_port": "Read port", "hbf_ecc_dec": "ECC decoder",
 "hbf_rd_core": "Page buffers, crossbar", "hbf_wr_ctl": "Write control", "hbf_dat": "Write data, encoder, arbiter", "hbf_blk": "Block management", "hbf_mgt": "Registers, log, heat control",
 "hbf_boot": "Start-up, saved tables", "hbf_base_die_ch": "Between the blocks: wiring, sideband", "hbf_die_band": "Wiring to the PHY", "hbf_die_pins": "Pins to the core dies"}
