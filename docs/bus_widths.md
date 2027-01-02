<!-- model/bus_widths.py writes the parts between the marks; change the rest here. -->

# How wide every bus has to be

The way of the data runs from the flash cells over the base die and the link to the expert tiles, from there to HBM and back, and from HBM over the network
to the attention and vector tiles, to the other die and to the host. This page lists every bus on that way: its width, what it can carry, what MiniMax M4 and
DeepSeek-V4.1-Flash ask for, and what half or twice the width would do to the speed.

## Answer

<!-- answer -->
1. **The widths of the plan are right, three widths of today's circuits are too small** (lines 4 and 6). Half the width of any bus in the sweep costs the mean of all 38 model files (35 real, 3 invented) 0.2 to 21.7 %, twice the width brings at most 1.0 %.
2. **Bottleneck today: the link to the flash stacks**, counted with the 192 GB/s per channel that the HBF standard promises. In the busiest millisecond M4 \| V4.1-Flash use 100 \| 87 % of it, but only 75 \| 65 % of the buses before and behind it. 25 % more would bring M4 +17.4 \| +15.5 \| +12.9 % (8K \| 114K \| 294K tokens), 25 % more of anything else at most +0.9 %. In the simulation of single pages (294K) the link brings M4 +6.4 % at 219.4 GB/s and nothing at 240 GB/s with the settings that were tried, 25 % more HBM +3.2 %.
3. **Next: the HBM port.** 100 \| 94 % of its time is taken in the busiest millisecond (90 \| 86 % in the mean), and HBM4 fixes its width. V4.1-Flash is there already: 25 % more HBM would bring it +7.9 \| +7.3 \| +7.0 %, 25 % more link +6.4 \| +5.9 \| +5.6 % (in the simulation of single pages +4.8 and +1.3 %, at 294K). No bus that we could widen on the chip brings either model more than 1.8 %.
4. **First change, 0.34 mm² per die: eight result ports in the attention tile** (`NR` = 16 in `rtl/attn/attn_tile.sv`, today 64). Today's two cost V4.1-Flash 12.2 \| 11.8 \| 11.4 % (11,514 instead of 13,055 tok/s at 114K; 10.1 % in the simulation of single pages, 294K), for hours 10.5 % (294K), the mean 10.3 \| 6.4 %, M4 nothing. In RTL an output then takes 17.7 cycles instead of 75.2. `attn_head`, `attn_trunk` and `attn_group` then have to be laid out again. What counts for the decision, with four ports beside it, stands under "Eight result ports instead of two".
5. **Second change, 0 mm², for bursts only: count with the whole rate of the link.** Both ends carry 219.4 GB/s in RTL, the base die behind them 256. M4 +12.2 \| +10.7 \| +9.0 %, V4.1-Flash +3.4 \| +3.2 \| +3.0 % (at 114K 3,848 to 4,261 and 13,055 to 13,467 tok/s), mean of all files +2.4 \| +3.5 % (8K \| 114K). In the simulation of single pages it is less, +6.4 and +1.4 % at 294K, and M4 needs a new share of HBM for it (`k_share` 96). For hours it brings nothing: heat allows 0.60 TB/s per stack, and full speed lasts 29 to 37 ms, a quarter of an M4 step. It needs our own base die, and with the 114 planes that fit on a flash die a sense of at most 2.1 µs; at 3 µs the gain is zero.
6. **Third change, for 8-bit activations: their way.** 576 bits into the store (`xw_data` in `rtl/engine/expert_engine.sv`, today 288): V4.1-Flash loses 3.7 \| 3.4 \| 3.3 % without it. Eight lanes of the chain (`eng_xnet.sv`, today four): the mean loses 3.5 \| 1.4 % without them, the two main models nothing. Both belong to 8-bit activations (step 13 of the plan), which today's engine cannot take; with 4-bit activations 288 bits cost V4.1-Flash 0.7 \| 0.6 \| 0.5 %. All three widths of today together cost V4.1-Flash 15.9 \| 15.3 \| 14.8 % (11,054 tok/s at 114K), the mean 15.8 \| 8.8 %, M4 nothing.
7. **The network keeps 2,048 and 576 bits.** A memory plane of 1,024 bits saves about 5 mm² per die (8 by the area formula of the plan, 4.8 with the synthesised node), but costs M4 0.8 \| 1.8 \| 5.2 %, V4.1-Flash 11.3 \| 11.0 \| 10.7 % and the mean 13.5 \| 13.1 % (with the rate of its RTL at full load 10.0 \| 10.0 %). In the simulation of single pages, which knows no network but only the slower ports, V4.1-Flash loses 1.9 to 4.7 % and M4 nothing. Open is where its wires go: if not over the tiles, they share the tracks of the ring and near links and fill 93 %, with 1,024 bits 80 %; the plan allows 60 %.
8. **The ring link keeps 1,792 bits in both directions.** 896 would cost M4 9.5 \| 10.4 \| 11.9 %, V4.1-Flash 4.5 \| 4.3 \| 4.1 % (page by page at most 32 and 9 %, with 896 bits on the way back and the settings of the plan). The circuit that packs their words carries 224 GB/s in RTL, enough for the whole rate of the flash link; the link itself, with its registers and credits, is not built yet. Both ways together never fill more than 86 % of one of them: one set of wires would cost no speed and fill 37 instead of 59 % of the tracks, if our cell library had a driver that can let go of a wire.
9. **Nothing is so wide that a cut would pay.** Least used are the copies (1 \| 1 %, on the wires of the weights), the writes to flash (7 \| 7 %), the down results (6 \| 8 %) and the results into a memory port (12 \| 14 %). Half of the last frees 4,096 wires per die (1.6 % of the tracks) and costs the mean 1.5 \| 1.0 %, Qwen3.8-Flash-Next-125B-A6B 12 %. Energy is no reason either: all buses on the chip take 5 J of an M4 step, memories, links and standby 186 J.
10. **For hours heat counts, not width.** At 0.60 TB/s per stack none of the 10 smaller widths that were tried costs M4 more than 0.7 %. V4.1-Flash then lives from experts in spare HBM, and the ring link carries them back: with 896 bits it loses 23.1 \| 22.1 \| 21.4 %.
<!-- end of answer -->

<img src="img/bus_widths.svg" alt="Use of every bus in the busiest millisecond of a step, as bars for MiniMax M4 and DeepSeek V4.1-Flash" width="900">

## Eight result ports instead of two

An attention tile sums up the products of 128 rows, and the sums leave through its result ports. `rtl/attn/attn_tile.sv` has two of them today, one for 64 rows;
the plan counts with eight. A port passes one sum per cycle, and the next output waits until there is room again. So a product with few inputs waits for the
ports and not for the rows. What counts for the decision, with four ports as the way between:

<!-- ports -->
|  | 2 ports (today) | 4 ports | 8 ports (plan) |
|---|---|---|---|
| Cycles for an output in RTL, tile of 128 rows | 75.2 | 36.4 | 17.7 |
| A product runs at full speed from so many inputs on | 4,864 | 2,368 | 1,152 |
| **M4**, step model, tok/s: 8K \| 114K \| 294K | 3,850 \| 3,848 \| 3,816 | 3,850 \| 3,848 \| 3,818 | 3,850 \| 3,848 \| 3,818 |
| M4, change against today, % | - | +0.0 \| +0.0 \| +0.1 | +0.0 \| +0.0 \| +0.1 |
| M4, page by page, 294K, tok/s | 3,808 | not run | 3,809 (+0.0 %) |
| **V4.1-Flash**, step model, tok/s: 8K \| 114K \| 294K | 12,161 \| 11,514 \| 11,084 | 13,397 \| 12,636 \| 12,121 | 13,862 \| 13,061 \| 12,520 |
| V4.1-Flash, change against today, % | - | +10.2 \| +9.7 \| +9.4 | +14.0 \| +13.4 \| +13.0 |
| V4.1-Flash, page by page, 294K, tok/s | 10,301 | 11,227 (+9.0 %) | 11,435 (+11.0 %) |
| **Mean of all model files**, against a tile without this limit, %: 8K \| 114K | -10.3 \| -6.4 | -2.7 \| -1.6 | -0.5 \| -0.4 |
| mm² per die more than today, calculated | - | +0.11 | +0.34 |
| Wires for the sums of a tile | 106 | 212 | 424 |
| Layouts to be made again | - | `attn_head`, `attn_trunk`, `attn_group` | the same, and a new way for every second port |

Four ports bring V4.1-Flash +9.4 of +13.0 % in the step model and +9.0 of +11.0 % page by page, all at 294K. The change counts for hours, too: today's two ports
cost V4.1-Flash 10.5 % at 294K, 81.3 instead of 90.8 tok/s per user (`results/whole_step.json`). There the number of experts that stay in HBM is chosen again
for two ports, 67 instead of 70 for each layer and stack. With the 70 of the plan, as in the table for hours below, it is 13.0 \| 12.3 \| 11.9 %. With two ports
dots3-note (32 % at 8K) and Qwen3.8-Flash-Next-125B-A6B (29 % at 8K) lose most. M4 was not run page by page with eight ports; the table repeats its run without
a limit there.
<!-- end of ports -->

Nearly all of the loss comes from one product. By hand: a usual layer of V4.1-Flash (30 of 40) loses 98 µs of its 0.8 ms, and 85 of them in the product with
1,280 inputs and 32,768 outputs that makes the queries. It needs 20 cycles for an output, two ports take 75. M4 has no product with fewer than 5,120 inputs
(80 cycles), so it loses nothing.

What it costs beside the area:

- **`attn_head`** holds the ports and their memories. Its layout is accepted (79,004 cells, 67 memories, `docs/layout_state.md`) and would have to be made
  again.
- **`attn_trunk`** carries the sums of all ports but the first along the upper edge: 7 x 53 wires instead of 53. Its routed layout has inverted results and has
  to be made again anyway.
- **`attn_group`** keeps its pins. Only the number of cycles changes for which a group holds its sums back (`NGP`: 8 groups to a port today, 2 with eight
  ports). It is not routed yet.
- **A new way for every second port.** A column of the tile has two groups, and every second column goes up. With eight ports each column has a port of its own,
  so four of them begin at the lower edge. From there `attn_tile.sv` has only a bare wire to the upper edge, meant for small tiles in tests. Across a whole
  tile it needs registers, or a way through `attn_turn`, whose layout is accepted, too. With four ports every port begins in a column that goes down, and its
  way exists.

Not known yet:

- the timing of `attn_head` with four or eight ports; nobody has made a synthesis or a layout of it;
- whether the circuit behind the ports keeps up: `tile_out` has to take one sum from every port in every cycle, and it is only planned (`docs/design/soc.md`,
  section 9);
- the gain page by page at 8,000 and 114,400 tokens and for other model files. The runs were made with 294,000 tokens: two draws of the experts for two ports
  (-10.1 and -10.0 %), one for four and for eight.

## The buses

One row for each bus, in the order of the way. "Carries" is what is left for data in one direction. "Today" means that the circuit of today carries less than
the plan. The circuits of the network, of the ring link and of the copies (`rtl/soc/`) come in a later commit; the table says where that is so.

<!-- buses -->
| Bus | Bits | Where the width stands | Clock | Carries, GB/s | Overhead taken off | Measured in RTL, GB/s | What limits it | Fixed by a standard |
|---|---|---|---|---|---|---|---|---|
| Core-die bus, flash dies to base die | 2,304 | rtl/hbf/hbf_base_die_ch.sv:119 (nq_data, 2,304)<br>rtl/hbf/hbf_base_die_ch.sv:123 (ni_data, 2,304) | 1 GHz | 256 | 256 of the 2,304 bits are check bits | 256 whole channel, link without limit | 128 planes give 262 GB/s at 2 us | - |
| Decoders of the error correction, four in a channel | 512 | rtl/hbf/hbf_ecc_dec.sv:16 (o_data, 512)<br>rtl/hbf/hbf_rd_core.sv:404 (dq_data, 1,024) | 1 GHz | 64 | - | - | one word of 64 bytes per cycle | - |
| Read ports of a channel, four AXI ports of 512 bits (AXI over UCIe) | 4 x 512 | rtl/hbf/hbf_channel.sv:56 (r_data, 2,048)<br>rtl/link/npu_link_host.sv:24 (r_data, 2,048) | 1 GHz | 256 | - | 219.4 four ports; 64 one port | 64 GB/s a port, so all four are needed | HBF: 1, 2 or 4 ports of 512 bits |
| Link to the flash stack: UCIe module of 64 lanes at 32 GT/s, a flit of 2,048 bits per cycle | 2,048 | rtl/hbf/hbf_base_die_ch.sv:80 (r_lp_data, 2,048)<br>rtl/link/hbf_link_dev.sv:75 (lp_data, 2,048)<br>rtl/npu/npu_flash_end.sv:16 (r_pl_data, 2,048) | 1 GHz | 192 | the standard counts 75 % of 256 GB/s | 219.43 both link ends; 219.4 with the reader; 218.8 with staging and attention | the 64 lanes | HBF: 64 lanes, 32 GT/s at most |
| Words of a strip: readers, staging, both expert tiles | 2,048 | rtl/npu/npu_strip.sv:81 (hw_data, 2,048)<br>rtl/npu/npu_strip.sv:72 (ul_d_i, 2,048)<br>rtl/weight_stage.sv:86 (i_data, 2,048)<br>rtl/npu/npu_hbm_end.sv:13 (hw_d, 2,048)<br>rtl/npu/npu_rd_core.sv:42 (l_d, 2,048) | 1 GHz | 256 | - | 191.5 M4; the bench gives 192 | one word of 256 bytes per cycle | - |
| Ring link, experts on their way to HBM | 1,792 | docs/design/soc.md:142<br>rtl/soc/beat_pack.sv (not on main yet, branch work/cpu-mesh-dma) | 1 GHz | 224 | 7 words in 8 beats | 224 packed words, one offered in every cycle | HBM takes 256 GB/s if it only writes | - |
| Ring link, experts back from HBM | 1,792 | docs/design/soc.md:142<br>rtl/soc/beat_pack.sv (not on main yet, branch work/cpu-mesh-dma) | 1 GHz | 224 | 7 words in 8 beats | 224 packed words, one offered in every cycle | HBM gives 200 GB/s if it only reads | - |
| Copies between flash and HBM (DMA), words from flash | 2,048 | rtl/soc/chan_dma.sv (not on main yet, branch work/cpu-mesh-dma) | 1 GHz | 256 | - | 189.5 flash to HBM alone | the link, and HBM serves it after everything else | - |
| HBM port of 8 pseudo-channels | 2,048 | rtl/hbm/hbm_ctrl.sv:46 (hw_data, 2,048)<br>rtl/hbm/hbm_ctrl.sv:60 (kd_data, 2,048) | 1 GHz | 230 | reads 200, writes 256 GB/s, both at once 230 | 200 reads; 256 writes | bank groups of HBM4 (reads), word per cycle (writes) | HBM4: 256 pins a port |
| Near link, words from HBM to the network | 1,792 | docs/design/soc.md:139<br>rtl/soc/beat_pack.sv (not on main yet, branch work/cpu-mesh-dma) | 1 GHz | 224 | 7 words in 8 beats | 224 packed words, one offered in every cycle | HBM gives 200 GB/s | - |
| Near link, results into a port | 512 | docs/design/soc.md:137 | 1 GHz | 64 | - | - | four beats per word | - |
| Memory plane of the network, its busiest line | 2,048 | docs/design/soc.md:68<br>rtl/soc/mesh_node.sv (not on main yet, branch work/cpu-mesh-dma) | 1 GHz | 248.3 | 3 % for the change of clock between tiles | 256 a port alone; 203.9 a port, all at full load; 200 slowest port, all offer 200 | one word per cycle and line | - |
| Second plane, its busiest line | 576 | docs/design/soc.md:68<br>rtl/soc/mesh_node.sv (not on main yet, branch work/cpu-mesh-dma) | 1 GHz | 62.1 | 64 of 72 bytes, 3 % for the change of clock | - | one packet per cycle and line | - |
| Words into an attention tile | 2,048 | rtl/attn/attn_tile.sv:70 (kd_data, 2,048) | 1 GHz | 256 | - | - | the tile uses 64 bytes per cycle | - |
| Operands into the rows of an attention tile | 512 | rtl/attn/attn_tile.sv:45 (x_data, 512) | 1 GHz | 64 | - | - | one word of 64 bytes per cycle | - |
| Result ports of an attention tile | 8 x 52 (today 2 x 52) | rtl/attn/attn_tile.sv:28 (NR, 64)<br>docs/design/soc.md:230 | 1 GHz | 16 (today 4) | - | 3.4 with 2 ports; 7 with 4 ports; 14.4 with 8 ports | one sum per cycle and port, room for two outputs a port | - |
| Bridge to the other die, memory words | 2,117 | docs/design/soc.md:266 | 1 GHz | 236 | 250 of 256 bytes of a flit, 2,048 of 2,117 bits | - | one UCIe module each way | - |
| Bridge to the other die, small packets | 3 x 634 | docs/design/soc.md:266 | 1 GHz | 188 | three packets in a flit | - | one UCIe module each way | - |
| Activations into the store of a stack | 576 (today 288) | rtl/engine/expert_engine.sv:71 (xw_data, 288)<br>docs/design/soc.md:255 | 1 GHz | 72 (today 36) | scales counted | - | a packet of 128 activations per cycle | - |
| Chain of the activations past the expert tiles of a stack | 8 x 72 (today 4 x 72) | rtl/engine/eng_xnet.sv:26 (dn_data_o, 288)<br>rtl/engine/eng_xnet.sv:41 (up_data_o, 288)<br>docs/design/soc.md:256 | 1 GHz | 72 (today 36) | scales counted | 2.6 M4, four lanes, need of the bench; 6 V4.1-Flash, four lanes, need of the bench | eight words of 72 bits per cycle, four today | - |
| Sums of the experts of a stack to HBM | 256 | rtl/npu/npu_strip.sv:101 (o_data, 256)<br>docs/design/soc.md:304 | 1 GHz | 31 | places for words under way | - | 16 words a port under way | - |
| Results of the down matrices, strip to HBM and back | 128 | rtl/npu/npu_edge_b.sv:32 (pd_d, 128)<br>rtl/npu/npu_strip.sv:90 (pw_data, 512) | 1 GHz | 16 | - | - | a beat of 128 bits per cycle | - |
| Writes to flash, four lanes of 128 bits | 4 x 128 | rtl/link/npu_link_host.sv:30 (wr_d, 512)<br>rtl/npu/npu_rd_core.sv:46 (wr, 516) | 1 GHz | 51.2 | an address word for every four of data | 3.481 into the flash; 6.6 with 128 pages at a time; 64 link, four ports | the flash: 64 pages of 4 KiB in 75 us | - |
| Registers: chain past the strips, sideband of the link | 32 | rtl/npu/npu_channel.sv:46 (ca_i, 32)<br>rtl/hbf/hbf_base_die_ch.sv:96 (r_lp_cfg, 32) | 1 GHz; sideband 800 MHz | 0.1 | one access at a time | - | sideband of UCIe: 800 Mb/s | - |
| Link to the host | 512 | docs/design/soc.md:267 | 1 GHz | 64 | - | - | a word of 64 bytes per cycle; matters only when a model is loaded | - |
<!-- end of buses -->

- **1 GHz and 256 bytes** are the measure of the flash side: a channel moves one word of 2,048 bits per cycle at most. The link counts with 75 % of that, the
  share that the HBF standard calls "maximum user bandwidth" for 64 lanes at 32 GT/s. The other widths up to the expert tiles have a quarter in reserve.
- **HBM** gives less when it reads (200 GB/s, limited by its bank groups) than the 256 GB/s that its port could pass on. So its row shows the share of its time
  that is taken.
- **The network** has no single bus. Its two rows show the line that is used most. For the memory plane that is a line between the attention tiles or one of row
  6, where the vector tiles stand; for the second plane a line on which activations, sums and the messages of a quarter of the tiles meet.

## What the models ask for

Three numbers stand for requests of 8,000 \| 114,400 \| 294,000 tokens, 128 at a time. "Busiest ms" is the highest mean over any millisecond of a step. All
needs are calculated: the step model (`docs/step_model.md`) puts the work of a layer into its order, and `model/bus_widths.py` plays this order again and writes
down what moves when. An older script counted the same flows in another way (`studies/soc_arch/loads5.txt`, mean over the time between two streams of weights,
without the end of the step). Against it the replay gives 0.10 | 0.14 | 0.29 | 0.29 instead of 0.09 | 0.14 | 0.29 | 0.29 of a line for the words out of a port
(M4 and V4.1-Flash at 8K and 114K each), and between -9 and +10 % for results, bridge and sums.

<!-- needs -->
| Bus, one of them | Carries, GB/s | M4, mean | M4, busiest ms | use, % | V4.1-Flash, mean | V4.1-Flash, busiest ms | use, % |
|---|---|---|---|---|---|---|---|
| Core-die bus | 256 | 172.5 \| 172.4 \| 171.1 | 192.0 \| 192.0 \| 192.0 | **75 \| 75 \| 75** | 139.7 \| 131.6 \| 126.2 | 166.7 \| 166.7 \| 166.7 | **65 \| 65 \| 65** |
| Decoders of the error correction | 64 | 43.1 \| 43.1 \| 42.8 | 48.0 \| 48.0 \| 48.0 | **75 \| 75 \| 75** | 34.9 \| 32.9 \| 31.5 | 41.7 \| 41.7 \| 41.7 | **65 \| 65 \| 65** |
| Read ports of a channel | 256 | 172.5 \| 172.4 \| 171.1 | 192.0 \| 192.0 \| 192.0 | **75 \| 75 \| 75** | 139.7 \| 131.6 \| 126.2 | 166.7 \| 166.7 \| 166.7 | **65 \| 65 \| 65** |
| Link to the flash stack | 192 | 172.5 \| 172.4 \| 171.1 | 192.0 \| 192.0 \| 192.0 | **100 \| 100 \| 100** | 139.7 \| 131.6 \| 126.2 | 166.7 \| 166.7 \| 166.7 | **87 \| 87 \| 87** |
| Words of a strip | 256 | 172.5 \| 172.4 \| 171.1 | 192.0 \| 192.0 \| 192.0 | **75 \| 75 \| 75** | 139.7 \| 131.6 \| 126.2 | 166.7 \| 166.7 \| 166.7 | **65 \| 65 \| 65** |
| Ring link, experts to HBM | 224 | 79.0 \| 84.1 \| 82.5 | 180.1 \| 180.1 \| 180.1 | **80 \| 80 \| 80** | 67.0 \| 63.1 \| 60.5 | 94.5 \| 94.8 \| 95.5 | **42 \| 42 \| 43** |
| Ring link, experts back from HBM | 224 | 79.0 \| 84.1 \| 82.5 | 179.2 \| 180.7 \| 181.5 | **80 \| 81 \| 81** | 67.0 \| 63.1 \| 60.5 | 93.3 \| 93.3 \| 93.3 | **42 \| 42 \| 42** |
| Copies between flash and HBM (DMA) | 256 | 0.4 \| 0.4 \| 0.4 | 3.5 \| 3.5 \| 3.5 | **1 \| 1 \| 1** | 0.3 \| 0.3 \| 0.3 | 3.5 \| 3.5 \| 3.5 | **1 \| 1 \| 1** |
| HBM port of 8 pseudo-channels | 230 | 176.3 \| 191.2 \| 191.2 | 220.6 \| 225.1 \| 227.2 | **99 \| 100 \| 100** | 182.1 \| 174.0 \| 168.5 | 212.7 \| 212.7 \| 212.7 | **94 \| 94 \| 94** |
| Near link, words from HBM to the network | 224 | 15.1 \| 20.0 \| 23.2 | 124.1 \| 124.1 \| 124.1 | **55 \| 55 \| 55** | 40.7 \| 40.8 \| 40.8 | 152.5 \| 152.5 \| 152.5 | **68 \| 68 \| 68** |
| Near link, results into a port | 64 | 2.6 \| 2.3 \| 2.3 | 8.0 \| 7.7 \| 6.7 | **12 \| 12 \| 11** | 6.0 \| 5.6 \| 5.4 | 8.9 \| 8.9 \| 8.9 | **14 \| 14 \| 14** |
| Memory plane of the network | 248.3 | 36.0 \| 52.8 \| 53.3 | 142.1 \| 142.1 \| 142.1 | **57 \| 57 \| 57** | 48.9 \| 48.5 \| 48.5 | 152.5 \| 152.5 \| 152.5 | **61 \| 61 \| 61** |
| Second plane | 62.1 | 9.8 \| 9.9 \| 10.0 | 13.2 \| 13.1 \| 13.3 | **21 \| 21 \| 21** | 22.3 \| 21.2 \| 20.4 | 26.0 \| 26.0 \| 26.0 | **42 \| 42 \| 42** |
| Words into an attention tile | 256 | 23.7 \| 28.8 \| 29.7 | 64.0 \| 64.0 \| 64.0 | **25 \| 25 \| 25** | 24.5 \| 26.8 \| 28.4 | 62.7 \| 62.7 \| 63.6 | **24 \| 24 \| 25** |
| Operands into the rows of an attention tile | 64 | 2.3 \| 5.3 \| 5.1 | 17.8 \| 17.1 \| 13.6 | **28 \| 27 \| 21** | 8.8 \| 8.3 \| 8.0 | 15.4 \| 12.9 \| 12.9 | **24 \| 20 \| 20** |
| Result ports of an attention tile | 16 | 0.9 \| 0.8 \| 0.8 | 2.7 \| 2.6 \| 2.3 | **17 \| 16 \| 14** | 1.7 \| 1.6 \| 1.6 | 3.2 \| 3.2 \| 3.2 | **20 \| 20 \| 20** |
| Bridge to the other die, memory words | 236 | 32.6 \| 27.5 \| 27.3 | 124.1 \| 118.7 \| 103.7 | **53 \| 50 \| 44** | 47.3 \| 44.5 \| 42.7 | 84.3 \| 74.3 \| 74.3 | **36 \| 31 \| 31** |
| Bridge to the other die, small packets | 188 | 13.6 \| 12.4 \| 12.3 | 31.0 \| 29.7 \| 25.9 | **17 \| 16 \| 14** | 22.2 \| 20.9 \| 20.1 | 30.1 \| 29.1 \| 29.1 | **16 \| 15 \| 15** |
| Activations into the store of a stack | 72 | 1.9 \| 1.9 \| 1.9 | 4.1 \| 4.1 \| 4.1 | **6 \| 6 \| 6** | 5.5 \| 5.1 \| 4.9 | 8.8 \| 8.8 \| 8.8 | **12 \| 12 \| 12** |
| Chain of the activations past the expert tiles of a stack | 72 | 3.3 \| 3.3 \| 3.2 | 7.0 \| 7.0 \| 7.1 | **10 \| 10 \| 10** | 11.9 \| 11.2 \| 10.7 | 16.5 \| 16.5 \| 16.5 | **23 \| 23 \| 23** |
| Sums of the experts of a stack to HBM | 31 | 4.6 \| 4.6 \| 4.6 | 9.9 \| 10.0 \| 10.0 | **32 \| 32 \| 32** | 8.0 \| 7.5 \| 7.2 | 11.1 \| 11.1 \| 11.1 | **36 \| 36 \| 36** |
| Results of the down matrices | 16 | 0.4 \| 0.4 \| 0.4 | 0.9 \| 0.9 \| 0.9 | **6 \| 6 \| 6** | 0.9 \| 0.9 \| 0.8 | 1.3 \| 1.3 \| 1.3 | **8 \| 8 \| 8** |
| Writes to flash | 51.2 | 0.4 \| 0.4 \| 0.4 | 3.5 \| 3.5 \| 3.5 | **7 \| 7 \| 7** | 0.3 \| 0.3 \| 0.3 | 3.5 \| 3.5 \| 3.5 | **7 \| 7 \| 7** |
| Registers | 0.1 | 0.0 \| 0.0 \| 0.0 | 0.0 \| 0.0 \| 0.0 | **0 \| 0 \| 0** | 0.0 \| 0.0 \| 0.0 | 0.0 \| 0.0 \| 0.0 | **0 \| 0 \| 0** |
| Link to the host | 64 | 0.0 \| 0.0 \| 0.0 | 0.0 \| 0.0 \| 0.0 | **0 \| 0 \| 0** | 0.0 \| 0.0 \| 0.0 | 0.0 \| 0.0 \| 0.0 | **0 \| 0 \| 0** |
<!-- end of needs -->

A bus can slow a step down although its busiest millisecond is far from full. A layer of V4.1-Flash takes only 0.8 ms, and in it the words for the other die
move in short bursts, at the full speed of the bridge, while the tiles wait for them: it works a fifth of the step, but half its width costs 10 % of the speed.
The table above does not show that, the next one does.

## What holds the step up

Every part 25 % faster, one at a time, for requests of 8,000 \| 114,400 \| 294,000 tokens. The link gets at most the 256 GB/s of the buses before and behind it.

<!-- limits -->
| 25 % faster | M4, change in %, link at 192 GB/s | V4.1-Flash, change in %, link at 192 GB/s | M4, change in %, link at 219.4 GB/s | V4.1-Flash, change in %, link at 219.4 GB/s |
|---|---|---|---|---|
| Link to the flash stacks | +17.4 \| +15.5 \| +12.9 | +6.4 \| +5.9 \| +5.6 | +7.8 \| +7.6 \| +5.3 | +4.8 \| +4.4 \| +4.2 |
| HBM ports | +0.0 \| +0.1 \| +0.9 | +7.9 \| +7.3 \| +7.0 | +0.4 \| +1.8 \| +4.2 | +7.4 \| +6.8 \| +6.5 |
| Attention tiles | +0.0 \| +0.1 \| +0.9 | +3.7 \| +4.8 \| +5.5 | +0.4 \| +1.8 \| +2.9 | +3.7 \| +4.9 \| +5.7 |
| Vector tiles | +0.0 \| +0.0 \| +0.0 | +2.3 \| +2.2 \| +2.1 | +0.0 \| +0.9 \| +0.0 | +2.3 \| +2.2 \| +2.1 |
| Bridge to the other die | +0.0 \| +0.0 \| +0.0 | +1.3 \| +1.3 \| +1.2 | +0.0 \| +0.0 \| +0.0 | +1.3 \| +1.3 \| +1.2 |
| Results into the HBM ports | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 \| +0.0 |
| Latencies | +0.0 \| +0.0 \| +0.0 | +0.2 \| +0.2 \| +0.2 | +0.0 \| +0.0 \| +0.0 | +0.2 \| +0.2 \| +0.2 |
<!-- end of limits -->

M4 waits for the flash link and hardly for anything else. V4.1-Flash is balanced: HBM, link and attention tiles hold it up in this order, so no single change
brings it much.

## Half and twice the width

The first row shows tokens per second of the whole package, the others the change in per cent. The mean is taken over all model files of the step model.
"Tracks" is the share of the wires that fit through the narrowest place of a bus, on the layers that the plan gives to it; the plan allows 60 %. Areas are cells
at 60 % filling and memories, for one compute die. J per step holds memories, links, wires, routers and the power that flows without work, but not the
arithmetic; 114,400 tokens.

<!-- sweep -->
| Width | M4, tok/s: 8K \| 114K \| 294K, change in % | V4.1-Flash, change in % | Mean of all model files, 8K \| 114K | Use of this bus, busiest ms, M4 \| V4.1-Flash, % | Wires | Tracks at its narrowest place, % | mm² per die | J per step, M4 \| V4.1-Flash |
|---|---|---|---|---|---|---|---|---|
| As planned | 3,850 \| 3,848 \| 3,818 | 13,856 \| 13,055 \| 12,514 | 0 | - | - | - | - | 191.8 \| 40.5 |
| Memory plane 512 bits | -37.0 \| -39.6 \| -43.1 | -49.1 \| -48.3 \| -47.7 | -50.5 \| -49.5 | 60 \| 66 | -3,072 | 39 to 17 | -12.7 | 206.7 \| 46.2 |
| Memory plane 1,024 bits | -0.8 \| -1.8 \| -5.2 | -11.3 \| -11.0 \| -10.7 | -13.5 \| -13.1 | 75 \| 93 | -2,048 | 39 to 25 | -8.0 | 190.7 \| 41.3 |
| Memory plane 4,096 bits | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 \| +0.0 | +0.3 \| +0.2 | 29 \| 31 | +4,096 | 39 to 68 | +15.9 | 191.5 \| 40.5 |
| Second plane 288 bits | +0.0 \| +0.0 \| -0.1 | -3.7 \| -3.4 \| -3.3 | -2.9 \| -1.4 | 41 \| 80 | -576 | 39 to 35 | -2.0 | 190.9 \| 40.7 |
| Second plane 1,152 bits | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 | 11 \| 21 | +1,152 | 39 to 47 | +5.8 | 191.8 \| 40.5 |
| Ring link 896 bits each way | -9.5 \| -10.4 \| -11.9 | -4.5 \| -4.3 \| -4.1 | -3.2 \| -3.9 | 100 \| 67 | -57,344 | 59 to 38 | -1.4 | 166.3 \| 39.5 |
| Ring link 896 bits to HBM, 1,792 back | -9.2 \| -10.1 \| -11.6 | -1.7 \| -1.6 \| -1.6 | -1.9 \| -2.2 | 100 \| 72 | -57,344 | 59 to 38 | -1.4 | 166.4 \| 40.4 |
| Ring link 1,792 bits to HBM, 896 back | -0.4 \| -0.7 \| -3.4 | -4.1 \| -4.0 \| -3.8 | -1.9 \| -2.1 | 100 \| 67 | - | - | 0 | 177.8 \| 39.4 |
| Ring link 2,048 bits each way | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 | 71 \| 37 | +16,384 | 59 to 66 | +0.4 | 191.8 \| 40.5 |
| Ring link, one set of 1,792 wires for both ways | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 | 81 \| 42 | -59,264 | 59 to 37 | -1.3 | 191.8 \| 40.5 |
| Near link, words 896 bits | +0.0 \| +0.0 \| +0.0 | -4.5 \| -4.5 \| -4.4 | -6.6 \| -8.7 | 57 \| 98 | -14,336 | 59 to 54 | -0.7 | 191.3 \| 40.8 |
| Near link, words 2,048 bits | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 | 48 \| 60 | +4,096 | 59 to 61 | +0.2 | 191.8 \| 40.5 |
| Near link, results 256 bits | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 \| +0.0 | -1.5 \| -1.0 | 24 \| 28 | -4,096 | 59 to 58 | -0.2 | 191.8 \| 40.5 |
| Near link, results 1,024 bits | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 \| +0.0 | +0.5 \| +0.3 | 6 \| 7 | +8,192 | 59 to 63 | +0.4 | 191.8 \| 40.5 |
| Bridge with one UCIe module instead of two | +0.0 \| +0.0 \| -0.2 | -10.4 \| -10.1 \| -9.8 | -3.9 \| -1.9 | 84 \| 47 | - | 2 to 1 | -0.4 | 191.8 \| 41.2 |
| Bridge with four UCIe modules | +0.0 \| +0.0 \| +0.0 | +1.4 \| +1.4 \| +1.3 | +0.6 \| +0.3 | 32 \| 16 | - | 2 to 5 | +0.9 | 192.1 \| 40.4 |
| Chain of the activations 4 lanes (RTL of today) | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 \| +0.0 | -3.5 \| -1.4 | 20 \| 46 | -704 | - | 0 | 191.8 \| 40.5 |
| Chain of the activations 16 lanes | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 | 5 \| 11 | +1,408 | - | +0.1 | 191.8 \| 40.5 |
| Activations into the store 288 bits (RTL of today) | +0.0 \| +0.0 \| -0.1 | -3.7 \| -3.4 \| -3.3 | -2.9 \| -1.4 | 11 \| 25 | -288 | - | 0 | 190.9 \| 40.7 |
| Sums of the experts 128 bits | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 \| +0.0 | -1.2 \| -0.2 | 64 \| 72 | -128 | - | 0 | 191.8 \| 40.5 |
| Sums of the experts 512 bits | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 | 16 \| 18 | +256 | - | 0 | 191.8 \| 40.5 |
| Operands of an attention tile 256 bits | +0.0 \| +0.0 \| -3.1 | -5.0 \| -6.4 \| -7.4 | -2.2 \| -2.5 | 26 \| 30 | - | - | 0 | 191.4 \| 40.7 |
| Operands of an attention tile 1,024 bits | +0.0 \| +0.0 \| +0.0 | +1.8 \| +1.7 \| +1.6 | +0.9 \| +1.0 | 14 \| 14 | - | - | 0 | 190.6 \| 40.4 |
| Attention tile with 2 result ports (RTL of today) | +0.0 \| +0.0 \| +0.0 | -12.2 \| -11.8 \| -11.4 | -10.3 \| -6.4 | 53 \| 59 | - | - | -0.3 | 191.8 \| 41.1 |
| Attention tile with 4 result ports | +0.0 \| +0.0 \| +0.0 | -3.3 \| -3.2 \| -3.1 | -2.7 \| -1.6 | 32 \| 40 | - | - | -0.2 | 191.9 \| 40.7 |
| Attention tile with 8 result ports (plan) | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 \| +0.0 | -0.5 \| -0.4 | 16 \| 20 | - | - | 0 | 191.8 \| 40.5 |
| Strip words 1,024 bits, expert tiles half as fast | -31.0 \| -31.0 \| -30.4 | -16.7 \| -15.2 \| -14.6 | -21.7 \| -16.0 | 100 \| 99 | -2,048 | 30 to 15 | 0 | 179.6 \| 43.2 |
| Core-die bus and decoders 1,024 bits | -31.0 \| -31.0 \| -30.4 | -14.8 \| -12.4 \| -11.8 | -11.6 \| -13.0 | 100 \| 100 | - | - | 0 | 179.6 \| 41.8 |
| Core-die bus and decoders 4,096 bits | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 | 38 \| 33 | - | - | 0 | 191.8 \| 40.5 |
| Read ports of a flash channel: 2 | -31.0 \| -31.0 \| -30.4 | -14.8 \| -12.4 \| -11.8 | -11.6 \| -13.0 | 100 \| 100 | - | - | 0 | 179.6 \| 41.8 |
| Flash link used at 219.4 GB/s | +12.2 \| +10.7 \| +9.0 | +3.4 \| +3.2 \| +3.0 | +2.4 \| +3.5 | 100 \| 82 | - | - | 0 | 184.7 \| 39.4 |
<!-- end of sweep -->

Several changes at once:

<!-- pairs -->
| Width | M4, tok/s: 8K \| 114K \| 294K, change in % | V4.1-Flash, change in % | Mean of all model files, 8K \| 114K | Use of this bus, busiest ms, M4 \| V4.1-Flash, % | Wires | Tracks at its narrowest place, % | mm² per die | J per step, M4 \| V4.1-Flash |
|---|---|---|---|---|---|---|---|---|
| Flash link at 219.4 GB/s, ring link 2,048 bits | +12.2 \| +10.7 \| +9.0 | +3.4 \| +3.2 \| +3.0 | +2.4 \| +3.5 | - | +16,384 | 59 to 66 | +0.4 | 184.7 \| 39.4 |
| Flash link at 219.4 GB/s, bridge with four modules, operands 1,024 bits | +12.2 \| +11.3 \| +9.1 | +6.6 \| +6.3 \| +6.1 | +4.2 \| +5.1 | - | - | 2 to 5 | +0.9 | 184.4 \| 39.2 |
| Memory plane 1,024 bits, as fast as its RTL at full load | -0.5 \| -0.8 \| -1.8 | -8.0 \| -7.8 \| -7.6 | -10.0 \| -10.0 | - | -2,048 | 39 to 25 | -8.0 | 191.5 \| 41.0 |
| Memory plane 1,024 bits, near link words 896 bits | -0.8 \| -1.8 \| -5.2 | -12.4 \| -12.1 \| -11.7 | -14.7 \| -14.8 | - | -16,384 | 59 to 54; 39 to 25 | -8.6 | 190.7 \| 41.3 |
| Memory plane 1,024 bits, second plane 288 bits | -1.2 \| -3.0 \| -5.8 | -14.2 \| -13.6 \| -13.2 | -15.7 \| -14.2 | - | -2,624 | 39 to 21 | -10.0 | 193.9 \| 41.5 |
| Memory plane 1,024 bits, one set of wires for the ring link | -0.8 \| -1.8 \| -5.2 | -11.3 \| -11.0 \| -10.7 | -13.5 \| -13.1 | - | -61,312 | 59 to 37; 39 to 25 | -9.3 | 190.7 \| 41.3 |
| Memory plane 4,096 bits, operands 1,024 bits | +0.0 \| +0.0 \| +0.1 | +2.2 \| +2.1 \| +2.0 | +1.2 \| +1.2 | - | +4,096 | 39 to 68 | +15.9 | 190.4 \| 40.4 |
| Bridge with four modules, results 1,024 bits into a port | +0.0 \| +0.0 \| +0.0 | +1.4 \| +1.4 \| +1.3 | +1.0 \| +0.6 | - | +8,192 | 2 to 5; 59 to 63 | +1.3 | 192.1 \| 40.4 |
| Results 256 bits into a port, sums 128 bits | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 \| +0.0 | -2.7 \| -1.2 | - | -4,224 | 59 to 58 | -0.2 | 191.8 \| 40.5 |
| Widths of today's RTL: 2 result ports, chain 4 lanes, store 288 bits | +0.0 \| +0.0 \| -0.1 | -15.9 \| -15.3 \| -14.8 | -15.8 \| -8.8 | - | -992 | - | -0.4 | 190.9 \| 41.4 |
| Widths of today's RTL, flash link at 219.4 GB/s | +11.8 \| +10.5 \| +8.7 | -13.6 \| -13.1 \| -12.7 | -14.4 \| -6.1 | - | -992 | - | -0.4 | 185.3 \| 40.2 |
<!-- end of pairs -->

- Widths that are fixed by a standard were not changed: 64 lanes of a UCIe module, read ports of 512 bits, 256 data pins of an HBM port. Two read ports instead
  of four are allowed by the standard, but every port passes 64 GB/s.
- The words into an attention tile keep the width of the network, although the tile uses only a quarter of it. A narrower port would need room for a word in
  every node, and it would only shorten the wires between a node and the tile beside it.
- Operands of 1,024 bits have no price in the table: the rows of an attention tile would have to take 128 bytes per cycle, and today's `rtl/attn` takes 64. The
  row only shows what they could bring. The bridge with four modules has its price: 0.9 mm² and twice the length of die edge.
- Four lanes for writes to the flash, the store of the down results, the copies and the registers do not appear in the step model. Half their width would double
  their use: writes to flash and down results stay below 20 % even then.

### If the wires of the network cannot run over the tiles

The plan (`docs/design/soc.md`, section 16) puts the 5,512 wires on each side of a tile on M6 and M7 over the tile, and the tables above count them so. But the
finished layouts of the tile's parts fill M1 to M7. On M8 and M9 the rule file of the kit wants 1 µm between long wires, which such a bus cannot keep. If that
reading holds, channels on M4 and M6 beside every row of tiles are left, and they take their height from the place where the ring and near links pass. Both
together would fill more of its tracks than the 60 % that the plan allows:

<!-- beside -->
| Width | Tracks at the narrowest place, %, network over the tiles | network beside the tiles | M4, change in %, 8K \| 114K \| 294K | V4.1-Flash | Mean of all model files, 8K \| 114K |
|---|---|---|---|---|---|
| As planned | 59 | 93 | 0 | 0 | 0 |
| Memory plane 1,024 bits | 59 | 80 | -0.8 \| -1.8 \| -5.2 | -11.3 \| -11.0 \| -10.7 | -13.5 \| -13.1 |
| Second plane 288 bits | 59 | 89 | +0.0 \| +0.0 \| -0.1 | -3.7 \| -3.4 \| -3.3 | -2.9 \| -1.4 |
| Ring link, one set of 1,792 wires for both ways | 37 | 70 | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 |
| Memory plane 1,024 bits, second plane 288 bits | 59 | 77 | -1.2 \| -3.0 \| -5.8 | -14.2 \| -13.6 \| -13.2 | -15.7 \| -14.2 |
| Memory plane 1,024 bits, one set of wires for the ring link | 37 | 58 | -0.8 \| -1.8 \| -5.2 | -11.3 \| -11.0 \| -10.7 | -13.5 \| -13.1 |
<!-- end of beside -->

Half the memory plane alone is not enough and costs a lot of speed.

<!-- one_set -->
One set of wires for both ways of the ring link frees more and costs no speed in the step model: M4 moves experts both ways at once in 47 % of a step,
V4.1-Flash in 45 %, and then fills one set to 80 %. The time to turn the wires is not counted: with 21 registers on the longest way every turn leaves about 21
cycles empty, so the wires have to carry 84 beats (73 words, 4.6 pages) one way before they turn.
<!-- end of one_set -->

It also needs a driver that can let go of a wire, and our cell library has none. So the way over the tiles is worth a decision about the rule.

## For hours

At 85 °C a stack of 16 flash dies can be read with 0.60 TB/s, a fifth of its peak (`docs/heat.md`). The flash then holds everything up. Left: every expert comes
from flash. Right: as many experts as are best stay in spare HBM.

<!-- hours -->
| Width | M4, every expert from flash, tok/s: 8K \| 114K \| 294K, change in % | M4, experts in spare HBM | V4.1-Flash, every expert from flash | V4.1-Flash, experts in spare HBM |
|---|---|---|---|---|
| As planned | 835 \| 834 \| 833 | 940 \| 928 \| 897 | 3,719 \| 3,719 \| 3,719 | 12,825 \| 12,096 \| 11,623 |
| Memory plane 1,024 bits | -0.6 \| -0.6 \| -0.6 | -0.7 \| -0.7 \| -0.7 | -0.6 \| -0.6 \| -0.6 | -12.2 \| -11.6 \| -11.2 |
| Second plane 288 bits | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 \| +0.0 | -3.1 \| -2.8 \| -2.6 |
| Ring link 896 bits to HBM, 1,792 back | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 \| +0.0 |
| Ring link 1,792 bits to HBM, 896 back | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 \| +0.0 | -23.1 \| -22.1 \| -21.4 |
| Near link, words 896 bits | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 \| +0.0 | -0.2 \| -0.2 \| -0.2 | -6.1 \| -5.7 \| -5.5 |
| Bridge with one UCIe module instead of two | -0.1 \| -0.1 \| -0.1 | -0.1 \| -0.1 \| -0.1 | +0.0 \| +0.0 \| +0.0 | -11.3 \| -10.8 \| -10.4 |
| Attention tile with 2 result ports (RTL of today) | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 \| +0.0 | -13.0 \| -12.3 \| -11.9 |
| Strip words 1,024 bits, expert tiles half as fast | -0.1 \| -0.1 \| -0.1 | -0.1 \| -0.1 \| -0.1 | +0.0 \| +0.0 \| +0.0 | -24.7 \| -23.6 \| -22.9 |
| Core-die bus and decoders 1,024 bits | -0.1 \| -0.1 \| -0.1 | -0.1 \| -0.1 \| -0.1 | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 \| +0.0 |
| Read ports of a flash channel: 2 | -0.1 \| -0.1 \| -0.1 | -0.1 \| -0.1 \| -0.1 | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 \| +0.0 |
| Flash link used at 219.4 GB/s | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 \| +0.0 | +0.0 \| +0.0 \| +0.0 |
<!-- end of hours -->

## The changes that count, page by page

The tables above come from the step model: rates and the best order of the work, no single page. The simulator `model/sim` moves single pages through all 64
channels. A second engineer has checked it on 26 December; it is on main since 2 January 2027 ([notes](notes/notes_package_sim.md), the values to use are in
`results/package_sim_checked.json`). It plays 8 of the 64 layers of M4 and 13 of the 40 of V4.1-Flash; these count for the others, which repeat them. With 33
layers instead of 8 M4 gave the same speed, with both rates of the link.

In the runs of this section it gives 29.8 tokens per second and user for M4 and 89.5 for V4.1-Flash. The checked values are 29.1 and 87.6: M4 with a ring of 0.5 instead of 0.7 of a
layer, V4.1-Flash with the limit on open lots of tokens, which is off here; the differences between the rows below stay as they are. No page is read twice in these runs; the README says what late pages cost. The same
changes there, 128 requests of 294,000 tokens, writes in the pauses of the stream:

<!-- whole -->
| Change | M4: step model, % | M4: page by page, % | V4.1-Flash: step model, % | V4.1-Flash: page by page, % |
|---|---|---|---|---|
| as planned, tok/s | 3,818 | 3,809 | 12,514 | 11,452 |
| Flash link used at 219.4 GB/s | +9.0 | +6.4 (`k_share` 96) | +3.0 | +1.4 |
| Flash link 25 % faster | +12.9 | -4.2 (`k_share` 128) | +5.6 | +1.3 |
| HBM 25 % faster | +0.9 | +3.2 | +7.0 | +4.8 |
| Attention tile with 2 result ports (RTL of today) | 0 | 0 | -11.4 | -10.1 |
| Attention tile with 4 result ports | 0 | - | -3.1 | -2.0 |
| Attention tile with 8 result ports (plan) | 0 | - | 0 | -0.1 |
| Activations into the store 288 bits (RTL of today) | -0.1 | 0 | -3.3 | -3.0 |
| Widths of today's RTL: 2 result ports, chain 4 lanes, store 288 bits | -0.1 | - | -14.8 | -12.5 |
| Bridge with one UCIe module instead of two | -0.2 | -0.4 | -9.8 | -7.1 |
| Bridge with four UCIe modules | 0 | - | +1.3 | +1.9 |
| Near link, results 256 bits | 0 | +0.1 | 0 | -0.5 |
| Ring link 1,792 bits to HBM, 896 back | -3.4 | -32.2 | -3.8 | -9.4 |
| Memory plane 1,024 bits, as fast as its RTL at full load | -1.8 | 0 | -7.6 | -1.9 |
| Memory plane 1,024 bits, every port as slow as the slowest | - | -0.1 | - | -4.7 |

`k_share` is the part of HBM that the attention tiles are sure of, in 1/256; ring is the room in HBM for experts on their way, in parts of what a layer reads
from flash. As planned: M4 `k_share` 64, ring 0.7; V4.1-Flash `k_share` 224, ring 0.33. A faster link needs another share: with the 64 that is best at 192 GB/s
M4 loses 9.7 % at 219.4 GB/s, with 96 it gains 6.4 %. With 3 draws of the experts V4.1-Flash gains +1.4, +1.4, +0.2 %. With 240 GB/s M4 was slower than with 192
at every share that was tried (96, 128, 192): the ring then asks HBM for more than it can write beside the reads of the attention tiles. Few settings were
tried, and the link can always run slower.

Two rows of the table say less than the others. **Memory plane**: only the rate out of each port is lower there, as measured in RTL; the network itself, with
words that wait behind each other, is not in this simulation. **Ring link with 896 bits back**: it ran with the share and the ring of the plan, and nobody
looked for better ones. The link at 219.4 GB/s showed how much such settings can hide, so this loss is an upper limit.
<!-- end of whole -->

## Rates measured in RTL

<!-- rates -->
**Base die**: one complete channel, 128 planes, a sense of 2 µs, reads of whole pages through four ports. The link model takes as much as the column says.

| Link takes, GB/s | Pages from all planes in turn, GB/s | Pages in runs, GB/s | The planes could give, GB/s |
|---|---|---|---|
| 192 | 192 | 192 | 262.1 |
| 219 | 219 | 219 | 262.1 |
| 256 | 256 | 250.8 | 262.1 |
| no limit | 256 | 249.6 | 262.1 |

**Ring link and near link**: the circuit that packs 7 words of 2,048 bits into 8 beats of 1,792 (`rtl/soc/beat_pack.sv` (not on main yet, branch
work/cpu-mesh-dma)), 16 registers as wire, 60,000 cycles for each row, every word compared. The end of a link with its credits is not built yet.

| How the words come | Offered, GB/s | Arrived, GB/s | Beats in use | Longest queue before the link, words |
|---|---|---|---|---|
| always a word | 256 | 224 | 100 % | 4 |
| evenly | 192 | 192 | 100 % | 1 |
| evenly | 219.4 | 219.4 | 100 % | 1 |
| at random | 192 | 191.2 | 94.6 % | 6 |
| at random | 219.4 | 219.5 | 99.4 % | 20 |
| pages of 4 KiB | 192 | 192 | 89.1 % | 2 |
| pages of 4 KiB | 219.4 | 219.4 | 100 % | 3 |
| groups of four pages | 192 | 192 | 86.7 % | 8 |
| groups of four pages | 219.4 | 219.4 | 99.1 % | 8 |
| blocks from HBM | 200 | 200 | 92.8 % | 2 |
| pieces of 512 bytes from HBM | 200 | 200 | 100 % | 1 |
| single words, each alone | 120 | 120 | 93.8 % | 1 |
| single words, each alone | 128 | 128 | 100 % | 1 |

**Attention tile** of 128 rows, a matrix product with 40 outputs, every sum compared: cycles for an output. The rows need a cycle for every 64 inputs.

| Result ports | 64 inputs | 256 inputs | 512 inputs | 1,024 inputs | 2,048 inputs | 4,096 inputs | 4,864 inputs | 7,168 inputs |
|---|---|---|---|---|---|---|---|---|
| rows alone | 1 | 4 | 8 | 16 | 32 | 64 | 76 | 112 |
| 2 | 75.21 | 75.21 | 75.21 | 75.21 | 75.21 | 75.21 | 76 | 112.59 |
| 4 | 36.38 | 36.38 | 36.38 | 36.38 | 36.38 | 64 | 76.41 | 112.26 |
| 8 | 17.74 | 17.74 | 17.74 | 17.74 | 32 | 64 | 76 | 112 |

**HBM port** (controller in RTL with the HBM4 model): the ring takes the flash stream, the attention tiles read blocks of 4 KiB at random places as fast as they
can.

| `k_share` of the controller | Ring offered 192 GB/s: written \| read | Ring offered 219.4 GB/s: written \| read |
|---|---|---|
| 0 | 191.9 \| 35.6 | 214.1 \| 30.4 |
| 32 | 190 \| 46.3 | 190.8 \| 45.1 |
| 64 | 173.4 \| 61.1 | 172.6 \| 60.1 |
| 96 | 142.3 \| 86.5 | 142 \| 85.1 |
| 128 | 111.1 \| 112 | 110.6 \| 112.6 |
| 160 | 81.2 \| 135.1 | 81.7 \| 135.7 |

**Network** in RTL (`rtl/soc/mesh_node.sv` (not on main yet, branch work/cpu-mesh-dma), bench of the network): GB/s out of a memory port at 1 GHz, every node
with its own clock; HBM can give 200:

| Traffic | 2,048 bits | 1,024 bits | 512 bits |
|---|---|---|---|
| one memory port to a block of 4 x 4 tiles, every word for all 16: out of the port | 256 | 128 | 64 |
| one memory port to a block of 4 x 4 tiles, every word for one of them, in turn: out of the port | 256 | 128 | 64 |
| 16 ports of one half at once, each to the 16 tiles of its block in turn: out of one port | 237 | 119 | 59 |
| all 16 ports of a half at once, each to any of its 32 tiles: out of one port | 204 | 102 | 51 |
| all 16 ports of a half at once, each to any of its 32 tiles: out of the slowest port | 149 | 75 | 37 |
| all 16 ports of a half offer 200 GB/s each, to any of the 32 tiles: out of one port | 200 | - | - |
| all 16 ports of a half offer 200 GB/s each, to any of the 32 tiles: out of the slowest port | 200 | - | - |

The same mesh with one clock for all nodes would carry a little more. Share that is left with a clock of its own in every node, in per cent, all nodes sending
as much as they can; the plan counts with 97:

| Traffic | Memory plane | Memory plane without the delay of the wires | Second plane |
|---|---|---|---|
| all 32 ports, every word for any one tile of their half | 99.2 | 99.0 | 100.1 |
| 64 tiles, every word for any other tile | 98.7 | 98.9 | 98.4 |
| all nodes, words for any set of columns and rows | 98.6 | 100.5 | 99.9 |

One link alone carries a word in every cycle with wires of 0 to 1,500 ps each way.

A word takes 5.3 cycles per link with wires of 500 and 300 ps (the plan counts 6) and 3.3 more from socket to socket.

**Copies between flash and HBM** (`rtl/soc/chan_dma.sv` (not on main yet, branch work/cpu-mesh-dma), bench of the DMA: the strip with its readers and the DMA
between models of both memories, 128 planes). On 26 December, at 13:28 and 14:06 UTC, the circuit was repaired twice because pages of a window came late. The
last column says which rows were measured before that:

| What | Measured | Needed | Circuit |
|---|---|---|---|
| flash to HBM alone, one run of 8,192 pages | 189.5 GB/s | >= 180 | before the repairs |
| flash to HBM alone, one run of 8,192 pages, behind the first page | 191.8 GB/s | - | before the repairs |
| flash to HBM alone, list of 1,024 groups of four pages (resident experts) | 36.25 GB/s | - | before the repairs |
| flash to HBM alone, list of 1,024 scattered single pages | 9.062 GB/s | - | before the repairs |
| flash to HBM alone, share 1 | 1.056 GB/s | about 1 | before the repairs |
| HBM to flash alone, 640 pages, 64 pages at a time in the base die | 3.341 GB/s | - | before the repairs |
| HBM to flash alone, 640 pages, 128 pages at a time in the base die | 6.194 GB/s | >= 6.29 (90 % of 6.99) | before the repairs |
| HBM to flash alone, 2,048 pages, 128 pages at a time in the base die | 6.633 GB/s | >= 6.29 (90 % of 6.99) | before the repairs |
| weights while 1 % as many pages are written again, in windows, 64 pages at a time | 123.7 GB/s | - | before the repairs |
| weights while 1 % as many pages are written again, in windows, 128 pages at a time | 140.7 GB/s | - | repaired, 14:06 |
| weights beside copies flash to HBM with share 1, not stored | 99.5 % of the rate alone | >= 99 | repaired, 14:06 |
| weights beside copies flash to HBM with share 1, stored in the ring | 99.14 % of the rate alone | >= 99 | repaired, 14:06 |
| weights while 2 % as many pages are written again, in windows, 128 pages at a time | 111 GB/s | - | repaired, 14:06 |
| weights while 4 % as many pages are written again, in windows, 128 pages at a time | 77.58 GB/s | - | repaired, 14:06 |

The window with 1 % and 128 pages gave the same rate before and after the repairs. In all these runs nobody reads from the ring in HBM, and in those with
windows the weights only reach the staging memories. So the rows show what the windows cost the flash side, not a race for HBM. A run of pages comes at the rate
of the link. Lists reach less over the same wires, because eight orders are under way at most. It is not the width either that limits the writes: 128 pages at a
time bring twice as much as 64 over the same lanes, which could carry 51 GB/s. Beside writes the weights wait for planes that program, not for a wire. `share` =
1 is the setting for copies beside a running step.
<!-- end of rates -->

## Memory plane in a cycle model

Half a die of the plan: 8 x 4 attention tiles, 16 ports with 200 GB/s each, every tile reads blocks of 4 KiB as fast as it can. "Own blocks": every tile reads
others. The words of a fixed weight go to four or eight tiles at once.

<!-- network -->
| Width of the memory plane | Blocks ahead | What the tiles read | Tiles busy | Busiest link | Time for a block, ns | pJ per bit |
|---|---|---|---|---|---|---|
| 512 | 32 | own blocks | 23 % | 58 % | 6,221 | 0.26 |
| 512 | 32 | M4 attention | 38 % | 55 % | 5,767 | 0.25 |
| 512 | 32 | words for 4 tiles | 24 % | 55 % | 2,127 | 0.20 |
| 512 | 32 | words for 8 tiles | 43 % | 58 % | 1,048 | 0.12 |
| 1,024 | 32 | own blocks | 62 % | 70 % | 2,319 | 0.23 |
| 1,024 | 32 | M4 attention | 95 % | 69 % | 1,931 | 0.25 |
| 1,024 | 32 | words for 4 tiles | 69 % | 72 % | 621 | 0.18 |
| 1,024 | 32 | words for 8 tiles | 99 % | 66 % | 204 | 0.12 |
| 2,048 | 32 | own blocks | 99 % | 59 % | 221 | 0.25 |
| 2,048 | 32 | M4 attention | 99 % | 42 % | 185 | 0.29 |
| 2,048 | 32 | words for 4 tiles | 99 % | 55 % | 182 | 0.19 |
| 2,048 | 32 | words for 8 tiles | 99 % | 36 % | 177 | 0.12 |
| 4,096 | 32 | own blocks | 99 % | 30 % | 182 | 0.25 |
| 4,096 | 32 | M4 attention | 99 % | 21 % | 172 | 0.29 |
| 4,096 | 32 | words for 4 tiles | 99 % | 28 % | 174 | 0.20 |
| 4,096 | 32 | words for 8 tiles | 99 % | 18 % | 164 | 0.13 |
| 512 | 8 | own blocks | 21 % | 60 % | 1,770 | 0.25 |
| 512 | 8 | M4 attention | 41 % | 65 % | 1,623 | 0.23 |
| 512 | 8 | words for 4 tiles | 27 % | 60 % | 1,112 | 0.18 |
| 512 | 8 | words for 8 tiles | 47 % | 56 % | 587 | 0.10 |
| 1,024 | 8 | own blocks | 57 % | 69 % | 521 | 0.23 |
| 1,024 | 8 | M4 attention | 95 % | 68 % | 423 | 0.23 |
| 1,024 | 8 | words for 4 tiles | 61 % | 70 % | 381 | 0.19 |
| 1,024 | 8 | words for 8 tiles | 97 % | 57 % | 229 | 0.10 |
| 2,048 | 8 | own blocks | 98 % | 52 % | 190 | 0.22 |
| 2,048 | 8 | M4 attention | 97 % | 38 % | 188 | 0.26 |
| 2,048 | 8 | words for 4 tiles | 98 % | 50 % | 206 | 0.18 |
| 2,048 | 8 | words for 8 tiles | 98 % | 32 % | 179 | 0.11 |
| 4,096 | 8 | own blocks | 98 % | 26 % | 180 | 0.23 |
| 4,096 | 8 | M4 attention | 97 % | 19 % | 172 | 0.26 |
| 4,096 | 8 | words for 4 tiles | 98 % | 26 % | 171 | 0.18 |
| 4,096 | 8 | words for 8 tiles | 98 % | 16 % | 168 | 0.11 |
<!-- end of network -->

With 512 bits the tiles wait most of the time; the network is full then although its busiest link shows only 55 to 58 %, because words wait behind each other.
With 1,024 bits and 32 blocks ahead, weights that go to eight tiles still run at full speed and the attention of M4 at 95 % of it, but blocks of their own at 64
bytes per cycle only at 62 % and weights that go to four tiles at 69 %. The sweep uses the runs with 32 blocks ahead, as planned; the attention tile of today
asks for eight, which costs 2 % at 2,048 bits.

<!-- measured -->
**Beside its RTL.** In the bench of the network all ports send as much as they can, every word to any one tile of their half (table above). Out of a port come
204 GB/s with 2,048 bits and 102 GB/s with 1,024 bits, out of the slowest port 149 and 75. HBM can give 200, and V4.1-Flash asks for 152 in its busiest
millisecond (mean of all ports). If every port offers the 200 GB/s of HBM, 2,048 bits bring everything through, 200 GB/s out of the slowest port too. So 2,048
bits are enough and 1,024 are not. The cycle model is more careful than the RTL, 80 GB/s with 1,024 bits, because its tiles read whole blocks of 4 KiB and have
32 of them under way at most. With the rate of the RTL a plane of 1,024 bits would cost the mean 10.0 \| 10.0 % instead of 13.5 \| 13.1 %.
<!-- end of measured -->

Could one direction be narrower than the other? The same half die as a steady flow: load of the busiest link along the columns \| along the rows, in per cent of
what it carries.

<!-- flow -->
| What the tiles read | 2,048 bits along the columns, 2,048 along the rows | 2,048 bits along the columns, 1,024 along the rows | 1,024 bits along the columns, 2,048 along the rows |
|---|---|---|---|
| own blocks | 38 \| 50 | 38 \| 100 | 75 \| 50 |
| M4 attention | 21 \| 29 | 21 \| 57 | 43 \| 29 |
| words for 4 tiles | 12 \| 50 | 12 \| 100 | 25 \| 50 |
| words for 8 tiles | 6 \| 31 | 6 \| 62 | 12 \| 31 |
<!-- end of flow -->

No. The links along the rows spread the words over the tiles and are full with 1,024 bits; they are also the ones that cost height when they run in channels.
The links along the columns have reserve in this picture, but every port puts its whole rate into the first one: 200 GB/s, and 1,024 bits carry 128.

## Where these numbers stop being valid

- **Step model** (`model/step`): it counts rates, not single words. Waiting that comes from short bursts is in it only as a fixed latency. The share of HBM's
  time that attention gets while the ring fills was measured with 192 GB/s of ring writes (`model/step/hbm_share.json`). With 219.4 GB/s it is the same within 3
  % (table above), and the gain of the faster link does not change when these shares are used.
- **Single pages**: the step model does not know them. The table "The changes that count, page by page" shows what that hides: the gain of a faster link
  shrinks and comes only with a new share of HBM, and with the settings that were tried 240 GB/s brought M4 nothing; more HBM brings M4 more, V4.1-Flash less
  than the step model says. The settings of the share and the ring were tried by hand, a few values each, and for the narrower buses not at all.
- **Late second parts**: since 26 December, 14:18 UTC, the step model counts that the second part of an expert may come after tile B has begun with the first
  one, and then goes to HBM and back. This page counts these bytes on the ring link, too. V4.1-Flash lost 0.3 % by it, M4 nothing.
- **Network** (`studies/soc_noc/noc.py`): one plane, half a die, no vector tiles, no results on their way back, ports filled evenly. A plane of 4,096 bits is
  the one of 2,048 bits with a clock twice as fast.
- **Attention tile**: the first row of the sweep has no limit for its result ports. The row with eight ports has the rate that was measured in RTL.
- **Single model files**: how a layer is cut is chosen with a simple estimate, so a wider bus can come out slower for one file. Differences below 3 % for a
  single file say nothing.
- **Replay**: the bytes of a record are spread evenly over its time. So means over less than a millisecond say nothing.
- **Lines of the network** (`plane_lines`, `second_line`): flows are spread evenly over ports and tiles. A step table that puts two busy tiles into one row
  fills a line faster.
- **Wires and areas** (`studies/soc_arch/wires.py`, `geo5.py`): formulas, calibrated on two routers and on RAM densities, with the places of the drawn floor
  plan. No layout with these widths exists. The synthesis of a node with its links gives 0.116 mm² for each plane instead of 0.177, and 0.061 with 1,024 bits.
  So the areas of the planes in the tables are a third too high: 1,024 bits save about 5 mm² per die, not 8.
- **Ring link, near link, bridge, chain, strip**: where the table of the buses names no measured rate, there is none; the rate is width times clock, less what
  the column "Overhead" says.

## How to repeat

```
python model/bus_widths.py            # everything except the cycle model of the network, a few minutes
python model/bus_widths.py --mesh     # with it
python model/bus_widths.py --check    # reads the widths from the RTL and the plan again, repeats the table and the sweep; half a minute of processor time
```

`--check` repeats every row of the sweep and of the combinations for the two main models, with area and wires, and two rows for all model files: today's two
result ports and the link at 219.4 GB/s. The means of the other rows, the limits and the rows for hours only come back with a new calculation.

`--part limits`, `sweep`, `pairs` or `hours` calculates one of the tables again. Rows of a bench come onto the page with `--rates base_die=FILE links=FILE
result_ports=FILE hbm_shares=FILE mesh_rtl=FILE dma_rtl=FILE`. They stay there until new ones come, like the runs of the cycle model.

The rates of base die, result ports, HBM port and packed link come from the benches below. Those of the network and of the copies come from the benches of these
blocks. `tb/soc/mesh`, `tb/soc/dma`, `rtl/soc` and `model/sim` are not on main yet (branch work/cpu-mesh-dma), so the last two lines work only there:

```
python tb/hbf_top/run.py widths PL_LG=7 BLK_LG=10 LB_W=2 STAGES=4                           # base die at four rates of the link
python tb/attn/run.py ports ROWS=128 NR=64                                                  # tile with two result ports; NR=32 four, NR=16 eight
MODULE=share_219 US=24 python tb/hbm/run.py eff N_PC=1 RATE=9375 PRESET=0                    # HBM port, ring at 219.4 GB/s
tb/soc/mesh/tb_ring.sv                                                                      # packed link; its first lines name the command
python model/sim/package_sim.py try model=minimax-m4 link=219.4 share=96 ring=.7            # one change, page by page; least=75.2 two result ports
```

`--check` fails if a width in the RTL or in `docs/design/soc.md` no longer agrees with the table, if the step model gives other numbers, or if this page shows
others than `results/bus_widths.json`.
