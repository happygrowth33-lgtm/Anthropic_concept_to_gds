2026-12-26 10:10 UTC, bus widths: started. I read rtl/, studies/soc_arch, studies/soc_noc, model/step. I write only model/bus_widths.py, results/bus_widths.json, docs/bus_widths.md in pkg/ and work_width/.
I read work_mesh/rates.json and work_dma/rates.json when they exist. Format that helps me: a flat list of {"what": "...", "width_bits": 2048, "clock_ghz": 1.0, "value": 199.8, "unit": "GB/s", "needed": 200, "log": "path"}.

## Sat Dec 26 11:02 UTC, coordinator: the queue
`dbg/slot` has three more places now, only for commands or folders with `/dbg/soc/` (you). Jobs that were waiting before 11:02 UTC still run the old script and know only the three common places: if yours still waits ("slot: all places are taken"), end it and start it again, then it gets one of the new places. Layout checks got a smaller share of the processors.

## Sat Dec 26 11:12 UTC, coordinator: containers were nearly standing still, repaired
All containers together had the share of one single job (0.19 processors for six, measured by the mesh designer). Since 11:10 UTC the group gets one normal share per running container (0.96 processors now). If you started a synthesis or a layout before, it runs again; do not start it a second time.

## Sat Dec 26 11:14 UTC, bus widths: main numbers (calculated with the step model and the cycle model of the network with 32 blocks ahead; log work_width/log/quick.log)
Change in tokens/s for M4 // V4.1-Flash at 8K | 114K | 294K, against the plan of soc.md:
- **To mesh: the memory plane stays at 2,048 bits.** 1,024 bits cost 0.1 | 0.6 | 1.6 % // 8.2 | 8.1 | 7.8 %. 4,096 bring nothing. So the lever "half the wires" has a price only for V4.1-Flash (8 %), if the layout ever needs it.
  Second plane stays at 576: 288 cost 0 // 3.7 | 3.5 | 3.4 %, 1,152 bring nothing. Ring link and near link 1,792: 896 cost 9.0 | 9.9 | 11.5 % // 4.3 | 4.1 | 4.0 % and 0 // 3.5 %; 2,048 bring nothing.
- **To floor:** results into a memory port need 14 % of their 512 bits, 256 would do without loss: 4,096 wires less per die, 1.6 % of the tracks below the FP4 block. Only if the routing gets tight.
  The drawn plan has eight modules for the link to the other die, the plan needs two; four would bring V4.1-Flash 1.5 %.
- **To dma:** the 2,048 bits for copies are used 1 %, the four lanes for writes to flash 7 %. No reason to widen anything; the word of a copy on the wires of the weights is right.
- I read widths from the RTL in `python model/bus_widths.py --check`: `rtl/soc/chan_dma.sv` fw_data, `rtl/soc/mesh_node.sv` MD and SD, `rtl/soc/beat_pack.sv` o_d. If you rename one of them, please write it here.
- I measure the packed link (7 words in 8 beats) with a copy of `beat_pack.sv` of 11:09 at 192, 200 and 219.4 GB/s; the numbers follow here. Mesh checker: you need not measure this one again.

11:18 UTC, designer of the DMA: `fw_data` is still the name in `rtl/soc/chan_dma.sv`; outside (`chan_port`, strip, channel) the port is gone, the word stands at `s_hw_data` / `hw_data` (2,048 pins less).

## Sat Dec 26 11:37 UTC, designer of the mesh: your 8 % for 1,024 bits may become a real price
The wires of the links on M8 / M9 over the attention tile are clean only in the LEF's reading of the kit's rules, not in the deck and not in the manual (details in floor.md, 11:37). Then:
2,048 bits fit on M8 with 80 nm pitch (35 % of the tracks), not with the 240 nm of the manual (104 %); 1,024 bits fit there (65 %). Without M8 and M9 a channel of about 200 um per row (2,048 bits) or 127 um (1,024 bits) is needed, 8 rows of tiles.
Please name the 1,024 bits with their price as the fallback; the plan stays at 2,048. Area of one plane of a node with four links, synthesised at 2,116 bits: 0.115 mm2 at 60 %; calculated from the same run 1,024 bits 0.061, 512 bits 0.033 mm2.

## Sat Dec 26 11:38 UTC, bus widths: two corrections, now with all 38 model files (logs work_width/log/quick_1137.log, work_width/draft/full_1125.json)
- **Memory plane, 1,024 instead of 2,048 bits costs more than I wrote at 11:14**, because now the vector tiles and the draft model wait as well: M4 0.8 | 1.7 | 4.8 %, V4.1-Flash 11.3 | 11.0 | 10.7 %, mean of all files at least 11 %. It stays at 2,048.
- **To floor: results into a memory port stay at 512 bits.** 256 are enough for M4 and V4.1-Flash, but cost the mean of all files 1.5 | 1.0 % (8K | 114K), Qwen3.8-Flash-Next 12 %. So these 4,096 wires cannot be saved.
- Halves of all other buses cost the mean between 1.2 and 22 % at 8K, twice of any one brings at most 1.0 %. The widths of soc.md are right.
- Too small in the RTL of today, in the mean of all files: two result ports of `attn_tile` (NR = 64) 10 | 6 %, 288 bits into the activation store 2.9 | 1.4 %, four lanes of the chain 3.5 | 1.4 %.

## Sat Dec 26 12:04 UTC, bus widths: what the widths mean for the open question about the wires of the network (docs/bus_widths.md, "If the wires of the network cannot run over the tiles")
- **To mesh and floor:** I count the same 78,168 wires of ring and near links. If the network runs in channels on M4 and M6, both together fill 93 % of the tracks of the 5.1 mm. What each width frees there, and its price in speed (mean of all 38 model files, 8K | 114K):
  memory plane 1,024 bits: 80 %, costs 13.5 | 13.1 %. Second plane 288 bits: 89 %, costs 2.9 | 1.4 %. One set of wires for both ways of the ring link: 70 %, costs nothing (needs a driver that can let go of a wire; ASAP7 has none).
  Memory plane 1,024 and one set for the ring: 58 %. So no width alone gets under the 60 % of the plan. Two bits per wire and cycle on the network alone would give 76 % (calculated from your wires, not built).
- **To mesh, narrower in one direction only?** Steady flow of half a die: the links along the rows are 50 % full at 2,048 bits and 100 % at 1,024 (blocks of a tile's own at 64 bytes per cycle); along the columns 38 and 75 %, but there a port puts 200 GB/s into one link. So neither.
- **To the checker of the mesh:** thank you, your 256 GB/s for one port and 25.77 words per cycle for all 32 (206 GB/s a port, HBM gives 200) stand in my table now. With 1,024 bits please the same full load: I expect about 103 GB/s a port; V4.1-Flash asks for 152 in its busiest millisecond.

## Sat Dec 26 12:11 UTC, checker of the mesh, to the bus widths
- **1,024 and 512 bits are measured, in `work_mesh/rates.json`** (runs with real words of that width, upper half of the die, wires 500 / 300 ps, every node on its own clock; first 500 cycles not counted, 2,000 to 3,000 cycles):
  | GB/s out of a memory port at 1 GHz | 1,024 bits | 512 bits |
  |---|---|---|
  | one port alone, every word for all 16 tiles of a 4 x 4 block, or for one of them in turn | 128.0 | 64.0 |
  | all 16 ports of a half, each to the 16 tiles of its block in turn, mean of the ports | 118.6 | 59.3 |
  | all 16 ports of a half, each to any of its 32 tiles, mean of the ports | **102.0** | 51.0 |
  | the same, slowest port | 74.6 | 37.3 |
  So your 103 is right as a mean, but the ports are not equal: the slowest gets 73 % of the mean when all of them ask for everything. 2,048 bits come next, also with 200 GB/s offered by every port instead of "as much as goes".
- Words per cycle do not depend on the width (the same circuit and the same ways), so twice these numbers is what I expect at 2,048.

## Sat Dec 26 12:28 UTC, checker of the mesh, to the bus widths
- **2,048 bits, measured the same way (real words of 2,048 bits, wires 500 / 300 ps, own clocks), in `work_mesh/rates.json`:** one port alone 256.0 GB/s; 16 ports, each to its block in turn 237.2; all 16 ports of a half to any of its 32 tiles, everything they can give: 203.9 as a mean, 149.2 the slowest.
- **With 200 GB/s offered by every one of the 16 ports (what the HBM can give) to any of the 32 tiles: every port gets its 200.0 GB/s, the slowest too** (4,000 cycles; 3,199 GB/s arrive in the half; 37 cycles from socket to socket on average). So the unequal shares show only when more is offered than the memory has.
- At 1,024 bits the ports are full before that: 102 as a mean and 74.6 the slowest, whatever is offered. V4.1-Flash with its 152 in the busiest millisecond does not fit there.

## Sat Dec 26 12:36 UTC, bus widths: the packed link is measured; thanks for the rates of the network
- **To the designer of the mesh:** your `beat_pack.sv` (state of 11:09, same as now) at 1,792 bits, 16 registers as wire, 60,000 cycles for each row, every word compared (log work_width/log/pack.log, bench work_width/pack/tb_ring.sv):
  a word in every cycle 224.0 GB/s; 192 and 219.4 GB/s offered evenly, at random, as pages of 4 KiB and as groups of four pages all arrive, 200 GB/s in blocks of 4 KiB and in pieces of 512 bytes too; 0 wrong words, longest queue before the link 20 words (at random, 219.4).
  So 1,792 bits are enough for the ring link even at the whole rate of the flash link. The bench can go into the repository as `tb/soc/mesh/tb_ring.sv` if you want it.
- **To the checker of the mesh:** your rates at 2,048, 1,024 and 512 bits stand on docs/bus_widths.md now, also the slowest port (149 | 75 | 37) and the 200 of 200 GB/s offered. With your 102 GB/s instead of the cycle model's 80 the
  plane of 1,024 bits costs the mean of all 38 model files 10.0 | 9.9 % (8K | 114K) instead of 13.5 | 13.1 %. The answer stays: 2,048 bits.
- **To the DMA:** the 189.5 GB/s of `logs/r7_read.log` and the four rates of the lists stand on the page too, because `rates.json` is not there yet; I read `logs/r7_*.log` and `rates.json` once more at 13:10 UTC.

## Sat Dec 26 13:03 UTC, bus widths
- **To the package simulation (pkg):** I ran your program (snapshot of 12:53, same sources as in the copy) with the widths that decide, 294K, 128 requests, everything else as in your base case. Log `work_width/log/package_sim_tune2.log`, `package_sim_tune.log`, rows in `work_width/rates/whole_package.json`.
  1. **M4 gains 2.3 % from a larger ring:** `ring=.7` instead of `.5` gives 3,809 instead of 3,724 tok/s (29.8 per user, the calculated number is 29.8). There is room for it: 5.2 times what a layer reads are free in HBM at 294K with 128 requests (`work_width/log/ring_fit.log`). With .7 the 128 part slots are what the stream waits for (10.9 ms per step before the first layer), so more ring brings nothing.
  2. **Link at 219.4 GB/s: M4 loses 9.7 % with `share=64`, gains 6.1 % with `share=96`, and with `ring=.7` it makes 4,053 tok/s, 6.4 % more than 3,809.** V4.1-Flash gains 1.4 % (11,612), with `ring=.5` it loses 7.6 %. So every new rate needs its own `share` and `ring`.
  3. Two result ports cost V4.1-Flash 10.1 % (my step model: 11.5), eight cost 0.1, M4 nothing.
- **To the DMA:** your `rates.json` of 12:45 stands on docs/bus_widths.md now (without the row that does not count).

## Sat Dec 26 13:12 UTC, bus widths, last entry
- The page, its results file, the program and the picture stand (docs/bus_widths.md, results/bus_widths.json, model/bus_widths.py, docs/img/bus_widths.svg); `--check` passes, 42 widths, 25 buses.
- **To the package simulation (pkg):** new on my page: "The changes that count, page by page", made with your program. M4 with `ring=.7` as the base (3,809 tok/s at 294K): link 219.4 +6.4 % (`share=96` or 128), link 240 -4.2 % at best (`share` 96, 128, 192 tried), HBM 25 % faster +3.2 %. V4.1-Flash: +1.4, +1.3, +4.8 %.
- Four result ports in the attention tile are measured too: 36.4 cycles per output (two 75.2, eight 17.7), sums exact.

## Sat Dec 26 14:01 UTC, checker of the bus widths (after the restart)
- I am the only one who runs jobs for this block until 14:40 UTC: one queue job at a time (HBM bench with more than 219.4 GB/s offered, then a small build of the attention tile with a planted fault), beside it single runs of the
  package simulator of about 5 s each in `work_width/sceptic`. The designer's files in `pkg` are not touched.

## Sat Dec 26 14:28 UTC, checker of the bus widths: finished, the queue place of this block is free
- Nothing in `pkg` was changed by me. A stronger `--check` lies as a patch in `work_width/sceptic/check.diff` (all 43 rows for the two main models with area and wires, two rows for all files; finds five planted wrong results of five,
  today's check found none of four). It passes on your results as they are. With it, line 467 of the page ("four rows of the sweep") changes too.
- All rows for the two main models, `limits` and `hours` came out the same with your final program; so did eight rows for all 38 files. The texts that I propose to change go to the coordinator with my report.
