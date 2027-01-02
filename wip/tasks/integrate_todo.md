# To do when the reports of the new blocks come (written 26 December, 11:00 UTC, by the coordinator)
1. Rewriting worn blocks: soc.md R21/R22 (l. 38), notes_soc_noc.md l. 38, notes_soc_cpu.md l. 37 and 43, hbf_top.md l. 25, whole.md l. 33 say 0.8 to 3.4 GB/s per stack. With 500,000 reads per block of 1,024 pages it is
   0.2048 % of the reads: 5.65 GB/s (M4 at 2.76 TB/s), 4.59 (V4.1-Flash at 2.24), 1.22 and 1.04 at the heat limit (checker's calc.py; designer agrees). Correct them, name both numbers of reads.
2. HBF side: no copy engine (0.18 % of the link, 0.35 % of the HBM ports, 0.5 W, no time), one small processor in the always-on part; hbf_ctl.md. Put into hbf_base_die.md, soc.md, HANDOVER 4.9, ontology d_hbf_ctl.
3. 128 instead of 64 programs at a time per channel halves the window that M4 needs (14.0 -> 7.0 ms per step; the end of a step has 7.0): 256 KiB more data memory in hbf_wr_core (frozen). Ask the owner.
4. Proof scripts: the version of b243d4a calls some different circuits equal (open wires, falling-edge flip-flops, alumacc fallback): merged scripts of wf_0c51e5ec, then all 23 proofs once more.
5. judged.md lacks attn_head and norm_rope_unit (no file `state` in their archives); stages.json entries of both lack the field `sign`; layout_state.md was filled by hand for them.
6. soc.md section 17: what exists after today (steps 2, 3, 8, parts of 6 and 18), what is missing: mem_node/mem_end (4), tile_ctl/tile_out (5), eng_adapter (7), vec_tile (9), bridge (10), firmware (11), demonstrator (12).
7. perf: a chip that starts without saved tables answers every block with "blank" (hbf_boot_tab m_new.blank); the bench of the complete channel needs a changed copy.

## Added 26 December, 12:15 UTC
8. soc.md section 1, "Left out, because no number asks for it": the line "a DMA engine" is overtaken: the owner asked for one (26 Dec 09:53 UTC) and the numbers ask for it too (rewriting worn blocks, keys and values in flash, loading). Correct it together with 11.2 (`chan_mem` -> `chan_port` + `chan_dma`), 17 (rows 2, 3, 6, 8: built; what is measured) and 21.
9. The window at the end of a step is too short for the rewriting as built (page 0 of a superblock needs 3.08 ms; V4.1-Flash leaves 2.06, M4 7.0 of 14.0 needed): into step_model.md, README condition, HANDOVER, soc.md 13, with the numbers of the package simulation (pkg, points a to e); field `pause` in the head of the table (ctl.h, dma_regs).
10. Links of the mesh on M8/M9: rules M8.S.8 and M9.S.8, three readings (deck 1 um, LEF 40 nm, manual 120 nm). The owner decides; ontology decision `d_mesh_wires`; way (2) costs 1.6 to 1.8 mm of height and 92 % of the tracks there.
11. Strip patch `work_floor/patches/strip_joints.patch` after the sceptic; then take the notes out of waiting.md and HANDOVER.
12. `hbf_die_aon` changes when the processor's window to the host's registers goes in: its layout is then out of date (accepted layout, say so in stages/blocks/HANDOVER); same for the bands and hbf_base_die_ch.
13. Bridge: `mesh_end` has `o_ready` since 12:02 UTC (back-pressure from the bridge); soc.md 5.5 allows it; write it into 12.
14. Round 2: BRIEF2.md, tasks {ref,mem,tile,eng,vec}_{design,check}.md; "ref" runs since 12:12 UTC (wf_4f1dfe1e-929), the other four wait for the end of round 1.

## Added 26 December, 14:27 UTC
15. The step model changed on main (c534928, another agent): V4.1-Flash 97.8 (was 98.1) tok/s per user, 12,514 (12,555) per package, two result ports 86.5 (86.7), M4 unchanged 29.8 / 3,818; slow compute die 720 MHz (fp8_row_core) instead of 739. Every page of the new blocks that names the old numbers has to follow
    (perf, pkg, bus_widths, soc.md). `Package.aside`: planes that a layer leaves out for the writes no longer cost capacity (128 instead of 105 requests in the row "spread over the planes").
16. With the HBF patch and MCU = 0 `hbf_mcu_pkg` and `hbf_mcu_ch` still have to stand in the file lists.

## Added 26 December, 15:55 UTC
17. Step tables: LEAD longer than erase plus program, a pause that fits a whole window (3.38 ms for V4.1-Flash); page 0 of a superblock last; KEEP rewrite to the last page of its block.
18. Engine registers per model (`[engine]` in studies/soc_arch/models/*.toml, `mktable.py` l. 295 and 381): values from sim:sceptic and perf:sceptic (17:15 and 18:40 UTC), not those of `tb/engine/test_speed.py:33` and `test_dispatch.py:158`.
19. T_PROG 1,266 units instead of 1,220 in `dma_regs.sv` l. 219; reserve of 4,000 cycles plus one flash read; HBM must take a read within 256 cycles (promise of the HBM controller, not proven).
20. Core settings: RV32MFast, BranchTargetALU and WritebackStage both 1 or both 0, never 0/1 (Ibex jumps wrong: `ibex_id_stage.sv:793`).
21. The strip joints (`strip_joints.patch`, on main) once more after the DMA's new ports.
22. `docs/design/mesh.md`: row beat_pack, "Not repeated yet" (7), "Stage reached" (6), "Detailed routing" (8); full rate up to 1,400 ps of wire, not 1,500.
23. DMA and strip are reset together, also after a lost link; the store of the down results is not connected to `chan_mem`; registers on the 3 to 11 mm wires to the 32 strips.
24. `cfg_ahead` (bound for a late channel) into the register map, the tables and dma.md; its files and the DMA's change the same modules (`npu_mid_core`, `npu_strip`, `npu_channel`): join them by hand, then both benches again.
25. Who drives RESETSB_n and RESETBD_n and reads READY and CATTRIP: nobody on the compute die, and soc.md does not name it (13 or 15). `npu_channel` into `expert_engine` (l. 153 takes `eng_channel`).
26. HBM pieces of 512 bytes (soc.md step 16): 2.2 % in soc.md l. 141 against 9 % by perf:sceptic; the speeds of the documents count on it. README has it as a fourth condition since 15:43 UTC.
27. `formal/hbf_mcu_held.py`: refuse two equal dies (`work_hbf/sceptic/patches/held_two_dies.patch`); `mesh_ctl/run.sh`: rebuild the model of the node when the RTL is newer.
28. `docs/notes/notes_hbf_die.md` l. 35: order of a channel reset when the link is already down (warning is in; final words after two:sceptic).

## Added 26 December, 16:05 UTC
29. **No layer and no copy before the links of all channels of a stack are up** (HANDOVER section 6 has it since 5dd5770): into soc.md (start-up), ctl.md, the program, `eng_adapter` (input `links_up`), a check in the program that is tested.
30. Changed benches of the first round: `tb/two_die/strip.sv` (DMA), `tb/npu/run.py`, `tb/npu/tb_flash_end.sv` (DMA; the flash-cell bench changes the same two files: join by hand).
31. A window for writes opens only at QUIET (nothing left to read); breaks over a running stream come up to 16.8 us late.

## Added 26 December, 16:17 UTC (from the second look at the mesh)
32. `start[2:0]` and `stat` of the links lead nowhere: no field in `soc_rec_pkg.sv`, no register, and the service chain would come too late (`ss_port` needs `start` before the reset ends). The small die (step 12) needs node registers for `stat`; a forced start needs straps. Until then a missing link cannot be named by the program.
33. No check on the words of the mesh (no parity, no CRC in `rtl/soc`): a word taken wrongly is not noticed. Decide: one parity bit per 64 bits, or say in soc.md that the clock margin alone guards the words.
34. `stat[7]` warns after 1,000 ps of movement, the plan expects up to 1,152 ps in the life of a chip: set the limit above it.
35. `flow/soc_link_sta.tcl` lacks the strict case of `flow/signoff.tcl` (5 % on every cell and wire, 25 and 10 ps of jitter); by hand about 30 ps are left on the credit before the jitter. Patch `work_mesh/sceptic/patch/link_strict.patch` (`STRICT=1`).
36. Patches of the second look: `work_mesh/sceptic/patch/{join_node_age,mesh_late_start,link_strict}.patch`.
37. Time of the attention of V4.1-Flash in the step model: 19.0 us per record, in truth 20.6 (three in a row, pieces of 512 bytes every 9 ns) or 24.5 alone; M4 15.1 to 15.3 (right). With refresh 10.1 ns per piece: 71.9 us for three.
38. `gray_port`: limit of its use on the page (wrong words at a 700 ps clock with wires 300 ps apart).

## Added 26 December, 16:25 UTC
39. Lost-link repair: together with `two_work/sceptic/patches/lost_link_retry_cnt.patch` (one line, `retry_cnt` cleared with `retry_stage`; matters only with RETRY_HOST = 1). With both dies: link lost with 5,152 words under way, back after 12.9 us, all 12,288 sums right (`two_work/sceptic/logs/link_s1.log`).
40. `hbf_mcu_die.patch` breaks main's `tb/hbf_die/cdc.py` and `run.py` (module lists): `work_hbf/sceptic/patches/after_die_patch.patch` on top; the die is then built without the processor unless asked (MCU = 0).
41. 128 programs at a time cost 2.1 mm2 per stack, not 1.4 (the data memory of `hbf_wr_dat` has two ports).
42. A page to the flash under way when only the link is reset can be written with wrong words and a good answer (14 or fewer of its 64 beats left): strip, link end and DMA always get their reset together, never the link alone (dma.md).
43. Flash end bench: `tb/npu/run.py` and `tb/npu/tb_flash_end.sv` changed on main (83b8a35) and by the DMA (one line each: `npu_wr_back` in the list, `.cu_k('0), .cu_d('0)`): join by hand.
44. Decisions D1 to D10 of `mail/round2.md` into soc.md 5.3, 5.5, 6.4, 8 (CHO, ACK, record given back at its end, end of a copy, `eng_copy`, `lasts`).

## Added 26 December, 16:54 UTC (second looks, decisions D1 to D25)
45. Decisions D1 to D25 of `mail/round2.md` into `docs/design/soc.md` (packets 5, memory 6, records 8, bridge 12, tiles 16, port lists 17); host link has its own node (0,7).
46. `work_mesh/sceptic/patch/mesh_fair.patch` (fair choice, second plane of `mesh_router.sv`) after its clean run and synthesis; `join_104.patch` (bench: events only from vector tiles and engine adapters).
47. `pkt_if.sv`: tags of answers that never came are not used again (from `pkt_if_late_answer.patch`, version of the controller's designer); ctl.md lines 112 and 113.
48. Timing of the links on finished wires (mail/mesh.md 16:42): strict case 59 ps set-up, -32 ps hold at SS; estimates on the global router's wires were wrong by up to 200 ps: replace them in mesh.md.
49. Base-die processor: `after_die_patch.patch`, `cdc_mcu_default.patch`, `link_bench_slow.patch`, `mid_bench_phase.patch`, `page_hbf_ctl.patch` on top of the three patches of the designer; layouts of `hbf_base_die_ch`, `hbf_die_band0/1` and `hbf_die_aon` out of date from then on.
50. `rules/check.py` line 45: `path_of("rtl")` does not take `--tree DIR` (ValueError).
51. `chan_dma_wr.sv`: input `lost`, code 14 (D and C agree in mail/dma.md 16:50, 16:54); the lost-link repair on the read side covers reads only; tie `lost` to 0 until it goes in.
52. List copies flash -> HBM reach 149 GB/s for 64 experts (table of 8 orders; 16 would repair it): open.
53. Two dies: `bench_page_numbers.patch` with `phy_model_damage.patch`, new rows from two:sceptic; `lost_link_retry_cnt.patch`.
54. Late bound: `dma_dut_gn.patch`; base of the induction in `formal/proofs.py` ("bmc", 2*n + 14); `formal/formal.json` text of the proof "late"; sentence about the fourth layer in `docs/design/late.md`.
55. `[engine]` of the step tables: M4 (3,4),(1,2),2; V4.1-Flash (2,3),(2,3),2; `ring` 0.5; `tools/soc/mktable.py` l. 295 (one set for every model).
56. With the 114 planes that fit, the reserve of the flash over the link is 6 % at a page time of 2.0 us and gone at 2.2 us (51.8 of 53.6 pages/us): keep it with every speed that says "2 us".
57. Decision D26: group number of operand reads {1, piece + 1, tag[1:0], set, line} into soc.md 6.4; every tile record goes to all tiles of the die, every record is needed for the end counter (two new rules of the table checker).
58. `work_hbf/sceptic/patches/band_bench_mcu.patch`: `tb/hbf_die_parts/run.sh band` left the 36 new pins of the band open without a word (false green); together with the die patch.
59. Speeds of V4.1-Flash "as the circuits stand": 72.6 with the 4-bit activations that today's tiles take (61.5 counts on 8 bits, step 13, not built); mail/sim.md 17:03.
60. soc.md 9: D28, two maxima of 4 keys per group of 8 rows for units of 4 keys (M4); soc.md 14: D24 final (M4 (3,4),(1,2),2, ring 0.48; V4.1-Flash (2,3),(2,3),2, ring 0.33).
61. Base-die processor (hbf:sceptic, `work_hbf/sceptic/REPORT_HANDED.md`): on top of the designer's three patches `after_die_patch.patch` (MCU = 0 as default), `held_two_dies.patch`, `cdc_mcu_default.patch`, `band_bench_mcu.patch`, `link_bench_slow.patch`, `mid_bench_phase.patch` (not run), `page_hbf_ctl.patch`, `rules_tree.patch`; then builds of tb/hbf_die, tb/two_die, tb/perf and synth.py; twin NCH=2 (its point 5.1).
62. Weak points of the design (hbf:sceptic F7, F8, F9, F11): mask register for stuck sensors before sensors are connected; input `forget` untested; watchdog limit without a key.
63. perf bench: `limits.patch`, `hbm_checks.patch`, all sums compared as the standard (mail/perf.md 17:10).
64. D27: `link_reset_min.patch` with the lost-link repair.
